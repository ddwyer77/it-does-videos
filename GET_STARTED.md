# 🚀 Get Started in 3 Steps

Your complete Batch Video Builder application is ready to use!

## Step 1: Install Dependencies (2 minutes)

```bash
# Navigate to project
cd "/Users/danieldwyer/Desktop/it does videos"

# Install FFmpeg (required for audio)
brew install ffmpeg

# Create Python virtual environment
python3.11 -m venv .venv

# Activate it
source .venv/bin/activate

# Install Python packages
pip install -r requirements.txt
```

## Step 2: Verify Installation (30 seconds)

```bash
# Run verification script
python scripts/verify_install.py
```

You should see all checks pass with ✓ marks.

## Step 3: Run the Application (now!)

```bash
# Make sure virtual environment is active
source .venv/bin/activate

# Launch the app
python -m app
```

**Or use the dev script:**
```bash
./scripts/dev_run.sh
```

## First Time Setup

When the app opens:

1. **Get Replicate API Token**
   - Visit https://replicate.com
   - Sign up/login
   - Go to Account → API Tokens
   - Copy your token

2. **Enter Token in App**
   - Paste token in the "Replicate API Token" field
   - Click "Test Token" to verify

3. **Test with Small Batch**
   - Use 1-3 test images (to minimize cost ~$0.12-0.40)
   - Optional: 1-2 audio files
   - Enter a simple prompt: "gentle camera movement"
   - Click "Run Batch"

## 📁 What You Got

```
it does videos/
├── app/                          ← Main application code
│   ├── core/                     ← Processing logic
│   └── ui/                       ← User interface
├── scripts/                      ← Helper scripts
│   ├── dev_run.sh               ← Quick launch script
│   ├── check_ffmpeg.py          ← FFmpeg checker
│   ├── verify_install.py        ← Installation verifier
│   └── package.sh               ← Future: create .app bundle
├── README.md                     ← Full documentation
├── QUICKSTART.md                 ← 5-minute guide
├── ACCEPTANCE_TESTS.md           ← Test checklist
├── PROJECT_SUMMARY.md            ← Architecture overview
└── requirements.txt              ← Python dependencies
```

## 🎯 Quick Workflow

1. **Select Folders**
   - Images: Your input photos
   - Audios: Background music/sounds
   - Output: Where to save results

2. **Enter Prompt**
   - Describe the desired video motion
   - Example: "slow zoom in with cinematic feel"

3. **Check Cost**
   - Review estimate before running
   - $0.04 per image + video cost

4. **Run Batch**
   - Click "Run Batch"
   - Monitor progress in real-time
   - Results in: `output_folder/TIMESTAMP/final_videos/`

## 💡 Tips

- **First run**: Test with 1-3 images
- **Costs**: Expansion $0.04/image, videos ~$0.10-0.30 each
- **Speed**: Videos take 1-3 minutes each to generate
- **Retries**: Use "Retry Failed" for any errors
- **Advanced**: Open Advanced ▾ section for concurrency control

## 📚 Documentation

- **Quick start**: `QUICKSTART.md`
- **Full manual**: `README.md`
- **Testing**: `ACCEPTANCE_TESTS.md`
- **Architecture**: `PROJECT_SUMMARY.md`

## ⚠️ Troubleshooting

**"FFmpeg not found"**
```bash
brew install ffmpeg
```

**"No module named PySide6"**
```bash
source .venv/bin/activate
pip install -r requirements.txt
```

**"Invalid API token"**
- Get new token from replicate.com
- Make sure you copied the full token

## 🎬 What It Does

1. **Expands** images to 9:16 aspect ratio (Bria AI)
2. **Generates** 10-second videos from images (Hailuo 2.3 AI)
3. **Muxes** random audio onto each video (FFmpeg)

Result: Professional 9:16 videos with audio, perfect for social media!

## ✅ Verification Checklist

Before first use:
- [ ] FFmpeg installed (`ffmpeg -version` works)
- [ ] Python 3.11+ installed
- [ ] Virtual environment created and activated
- [ ] Requirements installed (`pip install -r requirements.txt`)
- [ ] Verification script passes (`python scripts/verify_install.py`)
- [ ] Replicate API token obtained

## 🚦 Ready to Go!

Your application is complete and ready to use. Start with a small test batch, then scale up once you're comfortable with the workflow.

**Have fun creating videos!** 🎥

---

Need help? Check `README.md` for detailed documentation.

