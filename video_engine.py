import os
import textwrap
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from moviepy import AudioFileClip, ImageSequenceClip, concatenate_videoclips, VideoClip

def chunk_text(text: str, words_per_chunk=10):
    """Chunks text into small phrases for kinetic typography."""
    words = text.split()
    chunks = []
    for i in range(0, len(words), words_per_chunk):
        chunks.append(" ".join(words[i:i+words_per_chunk]))
    return chunks

def create_text_frame(text: str, bg_image_path: str, highlight_bbox=None, width=1280, height=720, zoom=1.0, page_img_cache=None):
    """Creates a text frame with the PDF page background, zoom, and highlight."""
    # Create dark base
    img = Image.new('RGB', (width, height), color=(15, 15, 20))
    
    # Load and resize PDF page
    page_img = None
    z_ratio = 1.0
    if page_img_cache and bg_image_path in page_img_cache:
        cache_data = page_img_cache[bg_image_path]
        page_img = cache_data['img'].copy()
        z_ratio = cache_data['ratio'] * zoom
    elif os.path.exists(bg_image_path):
        page_img = Image.open(bg_image_path).convert('RGBA')
        ratio = min(width / page_img.width, height / page_img.height)
        z_ratio = ratio * zoom
        new_size = (int(page_img.width * z_ratio), int(page_img.height * z_ratio))
        page_img = page_img.resize(new_size, Image.Resampling.BILINEAR)
        
    if page_img:
        # If zoom is dynamic we'd resize the cached image here, but we disabled zoom for speed.
        
        # Center the zoomed page image
        ox = (width - page_img.width) // 2
        oy = (height - page_img.height) // 2
        
        # 1. Draw highlight on the page image BEFORE pasting it to the main canvas
        if highlight_bbox:
            scaled_bbox = []
            for pt in highlight_bbox:
                scaled_bbox.append((pt[0] * z_ratio, pt[1] * z_ratio))
            
            hl_layer = Image.new('RGBA', page_img.size, (0, 0, 0, 0))
            hl_draw = ImageDraw.Draw(hl_layer)
            poly = [tuple(p) for p in scaled_bbox]
            hl_draw.polygon(poly, fill=(139, 92, 246, 80), outline=(139, 92, 246, 180))
            page_img = Image.alpha_composite(page_img, hl_layer)

        img.paste(page_img.convert('RGB'), (ox, oy))

    draw = ImageDraw.Draw(img)
    
    try:
        font = ImageFont.truetype("arialbd.ttf", 48)
    except:
        font = ImageFont.load_default()
    
    # Wrap text for subtitle
    wrapper = textwrap.TextWrapper(width=80) 
    wrapped_text = wrapper.fill(text=text)
    
    bbox = draw.textbbox((0, 0), wrapped_text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    # Position at the bottom
    padding = 30
    rect_padding = 20
    x = (width - tw) / 2
    y = height - th - padding - 80
    
    # Glassmorphism overlay
    overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rounded_rectangle([x - rect_padding, y - rect_padding, x + tw + rect_padding, y + th + rect_padding], 
                        radius=40, fill=(0, 0, 0, 180))
    img = Image.alpha_composite(img.convert('RGBA'), overlay).convert('RGB')
    
    draw = ImageDraw.Draw(img)
    draw.text((x, y), wrapped_text, font=font, fill=(255, 255, 255), align="center")
    
    return np.array(img)

def generate_video(audio_path: str, pages_data: list, words_data: list, output_dir: str):
    """
    Combines audio, PDF backgrounds, and word-level highlights into a video.
    """
    print(f"Generating video with Word-Level Highlights...")
    output_path = os.path.join(output_dir, "final_video.mp4")
    
    if not pages_data:
        raise ValueError("No pages data extracted from PDF. Conversion cannot proceed.")

    audio_clip = AudioFileClip(audio_path)
    total_duration = audio_clip.duration
    fps = 10
    
    # 1. Create a flat list of all OCR words for easy lookup
    all_ocr_words = []
    page_lookup = {} # page_img_path by char offset range
    for p in pages_data:
        word_list = p.get('words', [])
        all_ocr_words.extend(word_list)
        for w in word_list:
            page_lookup[w['start_char']] = p['image_path']

    # Cache pre-resized page images securely for extreme speed
    width = 1280
    height = 720
    page_img_cache = {}
    for p in pages_data:
        path = p['image_path']
        if path not in page_img_cache and os.path.exists(path):
            img_cv = Image.open(path).convert('RGBA')
            ratio = min(width / img_cv.width, height / img_cv.height)
            new_size = (int(img_cv.width * ratio), int(img_cv.height * ratio))
            img_cv = img_cv.resize(new_size, Image.Resampling.BILINEAR)
            page_img_cache[path] = {'img': img_cv, 'ratio': ratio}

    if not words_data:
        print("Warning: No word timing data available for video.")
        # Create a simple video with just the pages if no audio words detected
        frames = []
        for p in pages_data:
            frames.append(create_text_frame("", p['image_path'], page_img_cache=page_img_cache))
        
        # Ensure at least one frame exists if pages_data was empty (caught above)
        clip = ImageSequenceClip(frames, fps=1) 
        clip = clip.with_audio(audio_clip)
        clip.write_videofile(output_path, fps=fps, codec="libx264", audio_codec="aac")
        return output_path

    print(f"Compositing frames continuously...")
    
    chunk_size = 8
    text_chunks = []
    full_text_words = [w['text'] for w in words_data]
    for i in range(0, len(full_text_words), chunk_size):
        text_chunks.append(" ".join(full_text_words[i:i+chunk_size]))

    ocr_word_lookup = {w['start_char']: w for w in all_ocr_words}

    def make_frame(t):
        current_time = t
        
        # Linear scan for current word (few elements, very fast)
        active_tts_word = None
        current_word_idx = 0
        for i, w in enumerate(words_data):
            if w['start'] <= current_time:
                active_tts_word = w
                current_word_idx = i
            else:
                break
                
        if not active_tts_word and words_data:
            active_tts_word = words_data[0]
            
        # O(1) Dictionary lookup instead of O(N) array scan
        active_ocr_word = ocr_word_lookup.get(active_tts_word['offset'])
        
        default_bg = pages_data[0]['image_path'] if pages_data else ""
        bg_path = page_lookup.get(active_tts_word['offset'], default_bg)
        
        chunk_idx = current_word_idx // chunk_size
        current_subtitle = text_chunks[chunk_idx] if chunk_idx < len(text_chunks) else ""
        
        # Disabled continuous zoom to avoid forcing an image resize every single frame
        zoom = 1.0
        
        return create_text_frame(
            current_subtitle, 
            bg_path, 
            highlight_bbox=active_ocr_word['bbox'] if active_ocr_word else None,
            zoom=zoom,
            page_img_cache=page_img_cache
        )

    print("Creating video clip from frame generator...")
    clip = VideoClip(make_frame, duration=total_duration)
    clip = clip.with_audio(audio_clip)
    
    clip.write_videofile(
        output_path, 
        fps=fps, 
        codec="libx264", 
        audio_codec="aac",
        bitrate="8000k",
        preset="ultrafast",
        threads=4,
        logger="bar"
    )
    
    clip.close()
    audio_clip.close()
    
    return output_path

