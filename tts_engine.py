import edge_tts
import asyncio
import os

# Define premium voices available for selection
AVAILABLE_VOICES = {
    "us_male": "en-US-ChristopherNeural",
    "us_female": "en-US-AriaNeural",
    "us_guy": "en-US-GuyNeural",
    "uk_male": "en-GB-RyanNeural",
    "uk_female": "en-GB-SoniaNeural",
    "au_female": "en-AU-NatashaNeural"
}

def get_voice_options():
    """Returns a list of available voices for the frontend."""
    return [{"id": k, "name": k.replace("_", " ").title()} for k in AVAILABLE_VOICES.keys()]

async def _generate_audio(text: str, voice_id: str, output_path: str):
    voice = AVAILABLE_VOICES.get(voice_id, AVAILABLE_VOICES["us_female"])
    communicate = edge_tts.Communicate(text, voice)
    
    words_data = []
    search_start_idx = 0
    # Save audio while capturing metadata
    with open(output_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                # Fallback if API ever returns WordBoundary again
                words_data.append({
                    "text": chunk["text"],
                    "start": chunk["offset"] / 10000000.0,
                    "duration": chunk["duration"] / 10000000.0,
                    "offset": chunk.get("text_offset", 0)
                })
            elif chunk["type"] == "SentenceBoundary":
                sentence_text = chunk["text"]
                # Find sentence offset in full text
                sent_offset = text.find(sentence_text, search_start_idx)
                if sent_offset == -1:
                    sent_offset = search_start_idx # fallback
                
                search_start_idx = sent_offset + len(sentence_text)
                
                # Interpolate words
                words = sentence_text.split()
                if not words:
                    continue
                    
                total_chars = sum(len(w) for w in words)
                sent_start_sec = chunk["offset"] / 10000000.0
                sent_dur_sec = chunk["duration"] / 10000000.0
                
                current_time_sec = sent_start_sec
                current_char_idx = sent_offset
                
                for w in words:
                    w_len = len(w)
                    w_dur = (w_len / total_chars) * sent_dur_sec if total_chars > 0 else 0
                    
                    # Exact offset of this word within the main text
                    word_offset = text.find(w, current_char_idx)
                    if word_offset == -1:
                        word_offset = current_char_idx
                    
                    words_data.append({
                        "text": w,
                        "start": current_time_sec,
                        "duration": w_dur,
                        "offset": word_offset
                    })
                    
                    current_time_sec += w_dur
                    current_char_idx = word_offset + w_len

    return words_data

def text_to_speech(text: str, voice_id: str, output_dir: str):
    """
    Generates TTS audio from text.
    Returns the path to the generated audio file and word timing data.
    """
    if not text.strip():
         raise ValueError("No text provided for TTS.")
         
    output_path = os.path.join(output_dir, "output_audio.mp3")
    print(f"Generating audio to {output_path} with voice {voice_id}...")
    
    words_data = asyncio.run(_generate_audio(text, voice_id, output_path))
    
    print("Audio generation complete.")
    return output_path, words_data
