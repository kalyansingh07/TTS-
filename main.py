from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import os
import uuid
from typing import Optional

import ocr_engine
import tts_engine
import video_engine
import traceback

app = FastAPI()

# Allow CORS for local dev
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Create temp and output directories
TEMP_DIR = "temp"
OUTPUT_DIR = "outputs"
os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Mount the static folder to serve frontend (HTML/CSS/JS)
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def read_root():
    return FileResponse("static/index.html")

@app.get("/voices")
def get_voices():
    """Returns available voices."""
    return JSONResponse(tts_engine.get_voice_options())

# Dictionary to track background progress
jobs = {}

def process_job(job_id: str, pdf_path: str, voice_id: str):
    output_dir = os.path.join(OUTPUT_DIR, job_id)
    os.makedirs(output_dir, exist_ok=True)
    
    try:
        jobs[job_id] = {"status": "Extracting text & pages from PDF...", "progress": 25}
        text, txt_path, pages_data = ocr_engine.extract_text_from_pdf(pdf_path, output_dir)
        
        jobs[job_id] = {"status": "Generating Neural TTS Audio...", "progress": 50}
        audio_path, words_data = tts_engine.text_to_speech(text, voice_id, output_dir)
        
        jobs[job_id] = {"status": "Compositing Video with Word Highlights...", "progress": 75}
        video_path = video_engine.generate_video(audio_path, pages_data, words_data, output_dir)

        
        jobs[job_id] = {
            "status": "Complete", 
            "progress": 100, 
            "video_url": f"/download/{job_id}/final_video.mp4",
            "txt_url": f"/download/{job_id}/extracted_text.txt"
        }
        
    except Exception as e:
        error_msg = traceback.format_exc()
        print(f"Job {job_id} failed:\n{error_msg}")
        # Log to a persistent error file in the root
        with open("error.log", "a", encoding="utf-8") as f:
            f.write(f"\n--- Job {job_id} Error ---\n{error_msg}\n")
            
        jobs[job_id] = {"status": f"Error: {str(e)}", "progress": -1}
    finally:
        # Clean up input file
        if os.path.exists(pdf_path):
            os.remove(pdf_path)

@app.post("/upload")
async def upload_pdf(background_tasks: BackgroundTasks, file: UploadFile = File(...), voice: str = Form("us_female")):
    job_id = str(uuid.uuid4())
    pdf_path = os.path.join(TEMP_DIR, f"{job_id}.pdf")
    
    with open(pdf_path, "wb") as f:
         f.write(await file.read())
         
    jobs[job_id] = {"status": "Started", "progress": 10}
    
    # Run the processing asynchronously
    background_tasks.add_task(process_job, job_id, pdf_path, voice)
    
    return {"job_id": job_id}

@app.get("/status/{job_id}")
def get_status(job_id: str):
    if job_id not in jobs:
         return JSONResponse(status_code=404, content={"error": "Job not found"})
    return jobs[job_id]

@app.get("/download/{job_id}/{filename}")
def download_file(job_id: str, filename: str):
    file_path = os.path.join(OUTPUT_DIR, job_id, filename)
    if os.path.exists(file_path):
        return FileResponse(file_path, media_type="application/octet-stream", filename=filename)
    return JSONResponse(status_code=404, content={"error": "File not found"})
