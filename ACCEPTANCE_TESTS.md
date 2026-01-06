# Acceptance Tests

Test checklist to verify the application meets all requirements.

## Prerequisites Setup

- [ ] Python 3.11+ installed
- [ ] Virtual environment created and activated
- [ ] All requirements installed (`pip install -r requirements.txt`)
- [ ] FFmpeg installed (`brew install ffmpeg`)
- [ ] Valid Replicate API token obtained

## Test 1: With 3 Images + 3 Audios

**Goal**: Verify basic functionality with balanced input

### Steps
1. Create test folders:
   - 3 images (JPG/PNG)
   - 3 audio files (MP3/WAV)
   - Empty output folder
2. Run the application
3. Enter API token and test it
4. Select all three folders
5. Enter prompt: "gentle camera movement"
6. Check cost estimate (should show ~$0.12 for expansion + video cost)
7. Click "Run Batch"
8. Wait for completion

### Expected Results
- [ ] All 3 images successfully expanded to 9:16
- [ ] All 3 videos generated (10 seconds each)
- [ ] All 3 videos have audio muxed
- [ ] Each audio file used exactly once (no repeats)
- [ ] Output folders contain:
  - `expanded_images/` - 3 PNG files
  - `raw_videos/` - 3 MP4 files  
  - `final_videos/` - 3 MP4 files with audio
  - `run_logs/` - 1 log file + 1 JSON manifest
- [ ] Final videos play with audio
- [ ] Log shows no errors
- [ ] Progress bars reached 100%

## Test 2: With 5 Images + 2 Audios

**Goal**: Verify audio assignment with fewer audios than videos

### Steps
1. Create test folders:
   - 5 images
   - 2 audio files
   - Empty output folder
2. Run batch with prompt
3. Wait for completion

### Expected Results
- [ ] All 5 videos generated
- [ ] Audio assignment uses each audio at least twice
- [ ] Each audio used before repeating (1st cycle: both used, 2nd cycle: 3 more videos get audios)
- [ ] No crashes or errors
- [ ] All final videos have audio

## Test 3: Without Audio Folder

**Goal**: Verify graceful handling of missing audio

### Steps
1. Create test folders:
   - 3 images
   - NO audio folder selected
   - Output folder
2. Run batch
3. Click through warning about no audio

### Expected Results
- [ ] Images expanded successfully
- [ ] Videos generated successfully
- [ ] Mux stage skipped (marked as "Skipped" in UI)
- [ ] Output contains `raw_videos/` but `final_videos/` may be empty or contain copies
- [ ] No crashes
- [ ] Warning shown before running
- [ ] Log indicates audio muxing was skipped

## Test 4: Bad API Token

**Goal**: Verify error handling for invalid credentials

### Steps
1. Enter invalid API token (e.g., "invalid_token_12345")
2. Click "Test Token"
3. Try to run a batch

### Expected Results
- [ ] "Test Token" shows error message
- [ ] Error message is clear and helpful
- [ ] Attempting to run shows clear error
- [ ] No crash or hang
- [ ] User can correct token and retry

## Test 5: FFmpeg Missing

**Goal**: Verify graceful handling of missing FFmpeg

### Steps
1. Temporarily rename ffmpeg (or test on system without it):
   ```bash
   sudo mv /opt/homebrew/bin/ffmpeg /opt/homebrew/bin/ffmpeg.bak
   ```
2. Launch the application
3. Attempt to run a batch with audio

### Expected Results
- [ ] Application starts with warning about missing FFmpeg
- [ ] Warning message includes installation instructions
- [ ] Can still run image expansion and video generation
- [ ] Audio muxing fails with clear error message
- [ ] Log shows helpful error about FFmpeg
- [ ] Application doesn't crash

**Restore FFmpeg**:
```bash
sudo mv /opt/homebrew/bin/ffmpeg.bak /opt/homebrew/bin/ffmpeg
```

## Test 6: Single Audio for All Videos

**Goal**: Verify single audio mode

### Steps
1. Select 3 images
2. Select audio folder with multiple files
3. Change audio mode to "Single audio for all videos"
4. Select one specific audio file
5. Run batch

### Expected Results
- [ ] All 3 videos use the same selected audio file
- [ ] Audio assignment shown in items table
- [ ] Final videos all have identical audio

## Test 7: Audio Length Behaviors

### Test 7a: Loop Audio (Default)

**Steps**
1. Use video (10s) with short audio (3s)
2. Keep setting as "Loop audio"
3. Run batch

**Expected**
- [ ] Audio loops to fill 10 seconds
- [ ] Video is 10 seconds long

### Test 7b: Trim Video to Audio

**Steps**
1. Use video (10s) with short audio (5s)
2. Change setting to "Trim video to audio"
3. Run batch

**Expected**
- [ ] Final video is 5 seconds (trimmed to audio length)
- [ ] Audio plays for full duration
- [ ] Video is cut cleanly

## Test 8: Retry Failed Items

**Goal**: Verify retry functionality

### Steps
1. Start a batch
2. If items fail naturally, proceed
3. If not, simulate failure by disconnecting internet mid-batch
4. Wait for some items to fail
5. Restore connection
6. Click "Retry Failed"

### Expected Results
- [ ] "Retry Failed" button becomes enabled when failures occur
- [ ] Only failed items are retried (successful items not re-processed)
- [ ] Failed items restart from their failed stage
- [ ] Retry can be performed multiple times
- [ ] Eventually all items succeed (or permanently fail)

## Test 9: Cancel Job

**Goal**: Verify job cancellation

### Steps
1. Start a batch with 5+ images
2. Wait for 1-2 items to complete
3. Click "Cancel"
4. Observe behavior

### Expected Results
- [ ] "Cancel" button works
- [ ] Currently running tasks complete
- [ ] Remaining queued items marked as "Cancelled"
- [ ] No new tasks start
- [ ] Application remains responsive
- [ ] Can start a new batch after cancelling

## Test 10: Cost Estimation

**Goal**: Verify cost calculations

### Steps
1. Select 10 images
2. Observe cost estimate

### Expected Results
- [ ] Expand cost shown: $0.04 × 10 = $0.40
- [ ] Video cost shown as "unknown (time-based billing)"
- [ ] Total shows $0.40 + unknown

### With Override
1. Open Advanced section
2. Set "Assume $ per video" to 0.20
3. Observe cost update

### Expected Results
- [ ] Video cost now shown: $0.20 × 10 = $2.00
- [ ] Total estimated cost: $2.40
- [ ] Updates in real-time as you change override value

## Test 11: Progress Tracking

**Goal**: Verify UI updates during processing

### Steps
1. Run batch with 3 images
2. Watch the UI

### Expected Results
- [ ] Overall progress bar updates
- [ ] Stage counters update (Expand: X/3, Video: X/3, Mux: X/3)
- [ ] Items table shows per-item status with colors:
  - White/Gray: Queued
  - Yellow: Running
  - Green: Done
  - Red: Failed
  - Gray: Skipped
- [ ] Log panel shows real-time messages
- [ ] Log auto-scrolls to bottom
- [ ] Predict time shown for video generation when available

## Test 12: Output Structure

**Goal**: Verify correct output organization

### Steps
1. Run successful batch
2. Click "Open Output Folder"
3. Inspect contents

### Expected Results
- [ ] Folder named with timestamp (YYYYMMDD_HHMMSS)
- [ ] Contains subdirectories:
  - `expanded_images/` - PNG files with `__expanded` suffix
  - `raw_videos/` - MP4 files with `__hailuo` suffix
  - `final_videos/` - MP4 files with `__final` suffix
  - `run_logs/` - .log and .json files
- [ ] JSON manifest contains:
  - Job configuration
  - All items with status and paths
  - Timestamp
- [ ] Log file readable and contains all events

## Test 13: Advanced Settings

**Goal**: Verify advanced controls work

### Steps
1. Open Advanced section
2. Change concurrency settings:
   - Expand: 1
   - Video: 1
   - Mux: 3
3. Run small batch
4. Observe behavior

### Expected Results
- [ ] Advanced section collapses/expands with ▾/▴ indicator
- [ ] Sliders work and show values
- [ ] Processing respects concurrency limits
- [ ] Model dropdowns shown but disabled (MVP lock)
- [ ] Cost override works

## Summary Checklist

Before declaring MVP complete, ensure:

- [ ] All 13 tests pass
- [ ] No critical errors or crashes
- [ ] Error messages are clear and actionable
- [ ] UI is responsive and intuitive
- [ ] Cost estimates are accurate (for known costs)
- [ ] Logging is comprehensive
- [ ] Output files are correctly formatted
- [ ] Documentation is accurate

## Performance Benchmarks

For reference, typical performance:

- **Image expansion**: 10-30 seconds per image
- **Video generation**: 60-180 seconds per video (depends on Replicate queue)
- **Audio muxing**: 1-5 seconds per video

Total time for 10 images: ~20-40 minutes (mostly video generation)

## Notes

- Some tests require actual Replicate API calls and will incur costs
- Test with small batches (1-3 images) to minimize costs
- First runs may be slower due to model cold starts
- Video generation time varies based on Replicate server load

