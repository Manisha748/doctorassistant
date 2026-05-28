from fastapi import APIRouter, UploadFile, File, HTTPException
import whisper
import tempfile
import os

router = APIRouter()

# Load whisper model once (downloads on first use)
# Models: "tiny", "base", "small", "medium", "large"
try:
    model = whisper.load_model("base")
    print("✅ Whisper model loaded successfully")
except Exception as e:
    print(f"❌ Error loading whisper model: {e}")
    model = None


@router.post("/transcribe")
async def transcribe_audio(
    audio: UploadFile = File(...)
):
    if not model:
        raise HTTPException(status_code=500, detail="Whisper model not loaded")
    
    # Check file type
    if not audio.filename.endswith(('.wav', '.mp3', '.m4a', '.webm')):
        raise HTTPException(status_code=400, detail="Invalid audio format. Use wav, mp3, m4a, or webm")
    
    # Save temporary audio file
    temp_audio_path = None
    try:
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=os.path.splitext(audio.filename)[1]
        ) as temp_audio:
            content = await audio.read()
            temp_audio.write(content)
            temp_audio_path = temp_audio.name
        
        # Whisper transcription
        result = model.transcribe(temp_audio_path)
        
        return {
            "success": True,
            "text": result["text"].strip(),
            "language": result.get("language", "unknown")
        }
    
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "text": ""
        }
    
    finally:
        # Clean up temp file
        if temp_audio_path and os.path.exists(temp_audio_path):
            os.remove(temp_audio_path)


@router.get("/test")
async def test_voice():
    return {
        "status": "ready",
        "model_loaded": model is not None
    }