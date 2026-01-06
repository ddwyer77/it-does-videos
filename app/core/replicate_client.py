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

