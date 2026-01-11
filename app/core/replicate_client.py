"""Replicate API client wrapper for image expansion and video generation."""

import time
import base64
from pathlib import Path
from typing import Optional, Tuple, Dict, Any
import replicate
from replicate.exceptions import ReplicateError
import requests


class ReplicateClient:
    """Wrapper for Replicate API operations."""
    
    def __init__(self, api_token: str):
        """Initialize with API token."""
        # Strip and sanitize token
        api_token = api_token.strip() if api_token else ""
        api_token = ''.join(c for c in api_token if c.isprintable())
        
        # Log token length for debugging (not the token itself for security)
        print(f"[ReplicateClient] Initializing with token length: {len(api_token)}")
        if not api_token:
            print("[ReplicateClient] WARNING: Empty API token!")
        
        self.client = replicate.Client(api_token=api_token)
        self.api_token = api_token
    
    def test_connection(self) -> Tuple[bool, Optional[str]]:
        """
        Test the API connection.
        
        Returns:
            (success, error_message)
        """
        try:
            # Try to list models as a lightweight test
            list(self.client.models.list())
            return True, None
        except ReplicateError as e:
            return False, f"Replicate API error: {str(e)}"
        except Exception as e:
            return False, f"Connection error: {str(e)}"
    
    def expand_image(
        self,
        image_path: Path,
        target_aspect: str = "9:16"
    ) -> Tuple[bool, Optional[str], Optional[str], Optional[Dict[str, Any]]]:
        """
        Expand an image to target aspect ratio using bria/expand-image.
        
        Args:
            image_path: Path to input image
            target_aspect: Target aspect ratio (default "9:16")
            
        Returns:
            (success, output_url, prediction_id, metadata)
        """
        try:
            # Open image and create prediction
            with open(image_path, "rb") as f:
                prediction = self.client.predictions.create(
                    model="bria/expand-image",
                    input={
                        "image": f,
                        "aspect_ratio": target_aspect,
                    }
                )
            
            # Poll until complete
            prediction = self._wait_for_prediction(prediction)
            
            if prediction.status == "succeeded":
                # Output should be an image URL
                output_url = prediction.output
                if isinstance(output_url, list) and len(output_url) > 0:
                    output_url = output_url[0]
                
                metadata = {
                    'predict_time': prediction.metrics.get('predict_time') if prediction.metrics else None,
                    'id': prediction.id,
                }
                
                return True, output_url, prediction.id, metadata
            else:
                error_msg = f"Prediction failed with status: {prediction.status}"
                if prediction.error:
                    error_msg += f" - {prediction.error}"
                return False, None, prediction.id, {'error': error_msg}
                
        except ReplicateError as e:
            return False, None, None, {'error': f"Replicate API error: {str(e)}"}
        except Exception as e:
            return False, None, None, {'error': f"Unexpected error: {str(e)}"}
    
    def generate_video(
        self,
        image_path: Path,
        prompt: str,
        duration: int = 10
    ) -> Tuple[bool, Optional[str], Optional[str], Optional[Dict[str, Any]]]:
        """
        Generate video from image using minimax/hailuo-2.3.
        
        Args:
            image_path: Path to input image
            prompt: Text prompt for video generation
            duration: Video duration in seconds (default 10)
            
        Returns:
            (success, output_url, prediction_id, metadata)
        """
        try:
            # Convert image to data URI for reliable upload
            # This ensures the image data is properly included in the API request
            with open(image_path, "rb") as image_file:
                image_data = image_file.read()
                image_base64 = base64.b64encode(image_data).decode('utf-8')
                
                # Determine mime type from file extension
                extension = image_path.suffix.lower()
                mime_type = "image/png" if extension == ".png" else "image/jpeg"
                
                # Create data URI
                image_data_uri = f"data:{mime_type};base64,{image_base64}"
            
            # Create prediction with data URI
            # IMPORTANT: The parameter is "first_frame_image", not "image"!
            input_params = {
                "first_frame_image": image_data_uri,
                "prompt": prompt,
                "duration": duration,
                "resolution": "768p",  # 768p supports 10 seconds
                "prompt_optimizer": True,
            }
            
            print(f"DEBUG: Attempting prediction with input params: {list(input_params.keys())}")
            print(f"DEBUG: First frame image data URI length: {len(image_data_uri)} characters")
            print(f"DEBUG: Duration: {duration}s, Resolution: 768p")
            
            prediction = self.client.predictions.create(
                model="minimax/hailuo-2.3",
                input=input_params
            )
            
            # Debug logging
            print(f"DEBUG: Prediction created with ID: {prediction.id}")
            print(f"DEBUG: Prediction status: {prediction.status}")
            if hasattr(prediction, 'input'):
                print(f"DEBUG: Prediction input received: {prediction.input}")
            
            # Poll until complete
            prediction = self._wait_for_prediction(prediction)
            
            if prediction.status == "succeeded":
                # Output should be a video URL
                output_url = prediction.output
                if isinstance(output_url, list) and len(output_url) > 0:
                    output_url = output_url[0]
                
                metadata = {
                    'predict_time': prediction.metrics.get('predict_time') if prediction.metrics else None,
                    'id': prediction.id,
                }
                
                return True, output_url, prediction.id, metadata
            else:
                error_msg = f"Prediction failed with status: {prediction.status}"
                if prediction.error:
                    error_msg += f" - {prediction.error}"
                return False, None, prediction.id, {'error': error_msg}
                
        except ReplicateError as e:
            return False, None, None, {'error': f"Replicate API error: {str(e)}"}
        except Exception as e:
            return False, None, None, {'error': f"Unexpected error: {str(e)}"}
    
    def _wait_for_prediction(self, prediction, timeout: int = 600, poll_interval: float = 2.0):
        """
        Poll prediction until complete or timeout.
        
        Args:
            prediction: Replicate prediction object
            timeout: Maximum wait time in seconds
            poll_interval: Seconds between polls
            
        Returns:
            Updated prediction object
        """
        start_time = time.time()
        
        while prediction.status not in ["succeeded", "failed", "canceled"]:
            if time.time() - start_time > timeout:
                raise TimeoutError(f"Prediction {prediction.id} timed out after {timeout}s")
            
            time.sleep(poll_interval)
            prediction.reload()
        
        return prediction
    
    def download_file(self, url: str, output_path: Path) -> Tuple[bool, Optional[str]]:
        """
        Download a file from URL to local path.
        
        Args:
            url: Source URL
            output_path: Destination path
            
        Returns:
            (success, error_message)
        """
        try:
            # Ensure output directory exists
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Download with streaming
            response = requests.get(url, stream=True, timeout=300)
            response.raise_for_status()
            
            with open(output_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            
            return True, None
            
        except requests.RequestException as e:
            return False, f"Download error: {str(e)}"
        except Exception as e:
            return False, f"Unexpected error: {str(e)}"
    
    def run_demucs_vocals(
        self,
        audio_path: Path,
        model_slug: str = "ryan5453/demucs"
    ) -> Tuple[bool, Optional[Dict[str, str]], Optional[str], Optional[Dict[str, Any]]]:
        """
        Separate vocals from audio using Demucs.
        
        Args:
            audio_path: Path to input audio file
            model_slug: Demucs model slug (supports version hash: owner/name:version)
            
        Returns:
            (success, stem_urls_dict, prediction_id, metadata)
            stem_urls_dict contains keys: 'vocals', 'drums', 'bass', 'other'
        """
        try:
            with open(audio_path, "rb") as f:
                # Use client.run() which supports version hashes in format owner/name:version
                output = self.client.run(
                    model_slug,
                    input={"audio": f}
                )
            
            # client.run() returns output directly (blocking call)
            # Demucs output is typically a dict of stem URLs
            stem_urls = output
            
            metadata = {
                'model': model_slug,
            }
            
            return True, stem_urls, None, metadata
                
        except ReplicateError as e:
            return False, None, None, {'error': f"Replicate API error: {str(e)}"}
        except Exception as e:
            return False, None, None, {'error': f"Unexpected error: {str(e)}"}
    
    def transcribe_draft(
        self,
        audio_path: Path,
        language: Optional[str] = None,
        model_slug: str = "openai/whisper:4d50797290df275329f202e48c76360b3f22b08d28c196cbc54600319435f8d2"
    ) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]], Optional[str], Optional[Dict[str, Any]]]:
        """
        Transcribe audio for draft lyrics (high accuracy).
        Uses openai/whisper (large-v3) which is accurate for transcript text.
        
        Args:
            audio_path: Path to audio file (vocals)
            language: Language code or None for auto-detect
            model_slug: Whisper model slug
            
        Returns:
            (success, transcript_text, full_response, prediction_id, metadata)
        """
        try:
            with open(audio_path, "rb") as f:
                input_params = {"audio": f}
                if language and language != "auto":
                    input_params["language"] = language
                
                # Use client.run() with pinned whisper version
                response = self.client.run(
                    model_slug,
                    input=input_params
                )
            
            # Extract transcript text from response
            transcript_text = ""
            if isinstance(response, dict):
                # Try different keys
                if "transcription" in response:
                    transcript_text = response["transcription"]
                elif "text" in response:
                    transcript_text = response["text"]
                elif "segments" in response:
                    # Join segment texts
                    segments = response["segments"]
                    transcript_text = " ".join(seg.get("text", "").strip() for seg in segments if isinstance(seg, dict))
            elif isinstance(response, str):
                transcript_text = response
            
            metadata = {
                'model': model_slug,
                'language': language or 'auto'
            }
            
            return True, transcript_text, response, None, metadata
                
        except ReplicateError as e:
            return False, None, None, None, {'error': f"Replicate API error: {str(e)}"}
        except Exception as e:
            return False, None, None, None, {'error': f"Unexpected error: {str(e)}"}
    
    def run_whisper_timestamped(
        self,
        audio_path: Path,
        language: Optional[str] = None,
        model_slug: str = "victor-upm/whisperx:7ba900c2c0b050e1394c83b18c8c2b06e4214372db6b54b38a4e6e495e23edb6"
    ) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str], Optional[Dict[str, Any]]]:
        """
        Transcribe audio with word-level timestamps using WhisperX.
        
        Args:
            audio_path: Path to audio file (vocals)
            language: Language code (e.g. 'en', 'es') or None for auto-detect
            model_slug: Whisper model slug (supports version hash: owner/name:version)
            
        Returns:
            (success, transcript_data, prediction_id, metadata)
        """
        try:
            with open(audio_path, "rb") as f:
                input_params = {"audio": f}
                if language and language != "auto":
                    input_params["language"] = language
                
                # Use client.run() which supports version hashes in format owner/name:version
                transcript_data = self.client.run(
                    model_slug,
                    input=input_params
                )
            
            # client.run() returns output directly (blocking call)
            metadata = {
                'model': model_slug,
            }
            
            return True, transcript_data, None, metadata
                
        except ReplicateError as e:
            return False, None, None, {'error': f"Replicate API error: {str(e)}"}
        except Exception as e:
            return False, None, None, {'error': f"Unexpected error: {str(e)}"}
    
    def run_force_align_wordstamps(
        self,
        audio_path: Path,
        transcript_text: str,
        show_probabilities: bool = False
    ) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str], Optional[Dict[str, Any]]]:
        """
        Run forced alignment to get word-level timestamps for provided lyrics.
        
        Uses: cureau/force-align-wordstamps:44dedb84066ba1e00761f45c1003c5c19ed3b12ae9d42c1c1883ca4c016ffa85
        
        Args:
            audio_path: Path to audio file (typically vocals.wav)
            transcript_text: Exact lyrics text to align
            show_probabilities: Include confidence probabilities in output
            
        Returns:
            (success, alignment_data, prediction_id, metadata)
            alignment_data contains "output": list of {word, start, end, probability?}
        """
        try:
            with open(audio_path, "rb") as f:
                input_params = {
                    "audio_file": f,
                    "transcript": transcript_text,
                    "show_probabilities": show_probabilities
                }
                
                # Use client.run() with pinned version hash
                alignment_data = self.client.run(
                    "cureau/force-align-wordstamps:44dedb84066ba1e00761f45c1003c5c19ed3b12ae9d42c1c1883ca4c016ffa85",
                    input=input_params
                )
            
            # client.run() returns output directly (blocking call)
            metadata = {
                'model': 'cureau/force-align-wordstamps',
                'show_probabilities': show_probabilities
            }
            
            return True, alignment_data, None, metadata
                
        except ReplicateError as e:
            return False, None, None, {'error': f"Replicate API error: {str(e)}"}
        except Exception as e:
            return False, None, None, {'error': f"Unexpected error: {str(e)}"}

