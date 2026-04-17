import fitz  # PyMuPDF
import easyocr
import io
import os
import sys
import codecs
from PIL import Image

# Global reader instance
reader = None

def get_reader():
    """Lazy initialization of the EasyOCR reader."""
    global reader
    if reader is None:
        print("Initializing EasyOCR Model...")
        try:
            # Setting verbose=False to avoid progress bar encoding issues on Windows
            reader = easyocr.Reader(['en'], gpu=True, verbose=False)
        except Exception as e:
            print(f"Warning: GPU not available or Error initializing EasyOCR. Fallback to CPU: {e}")
            reader = easyocr.Reader(['en'], gpu=False, verbose=False)
    return reader


def _pdf_page_to_image(page):
    """Convert a PyMuPDF page to a PIL Image."""
    # Using a high DPI (300) for better OCR accuracy
    pix = page.get_pixmap(dpi=300)
    img_data = pix.tobytes("png")
    return Image.open(io.BytesIO(img_data))

def extract_text_from_pdf(pdf_path: str, output_dir: str):
    """
    Extracts text from a scanned PDF using EasyOCR and preserves page images.
    """
    print(f"Starting OCR on {pdf_path}...")
    doc = fitz.open(pdf_path)
    pages_data = []
    full_text_list = []
    
    # Create pages directory
    pages_dir = os.path.join(output_dir, "pages")
    os.makedirs(pages_dir, exist_ok=True)

    for page_num in range(len(doc)):
        print(f"Processing page {page_num + 1}/{len(doc)}...")
        page = doc.load_page(page_num)
        
        # 1. Convert to Image
        img = _pdf_page_to_image(page)
        
        # Save page image for the video engine to use as background
        page_img_path = os.path.join(pages_dir, f"page_{page_num}.png")
        img.save(page_img_path)

        # 2. Run EasyOCR - word level (no paragraph=True)
        reader = get_reader()
        results = reader.readtext(page_img_path)
        
        words_on_page = []
        current_offset = len("\n\n".join(full_text_list)) + (2 if full_text_list else 0)
        
        page_text_parts = []
        for res in results:
            if not res or len(res) < 2:
                continue
                
            bbox = res[0] # List of 4 points: [[x,y], [x,y], [x,y], [x,y]]
            text = res[1]
            
            # Simple word-by-word tracking
            words_on_page.append({
                "text": text,
                "bbox": bbox,
                "start_char": current_offset,
                "end_char": current_offset + len(text)
            })
            page_text_parts.append(text)
            current_offset += len(text) + 1 # +1 for space

            
        page_text = " ".join(page_text_parts)
        full_text_list.append(page_text)
        
        pages_data.append({
            "page_num": page_num + 1,
            "text": page_text,
            "image_path": page_img_path,
            "words": words_on_page
        })

    doc.close()
    
    combined_text = "\n\n".join(full_text_list)
    
    # Save the searchable text to a file
    searchable_txt_path = os.path.join(output_dir, "extracted_text.txt") 
    with open(searchable_txt_path, 'w', encoding='utf-8') as f:
        f.write(combined_text)
        
    print("OCR Complete.")
    return combined_text, searchable_txt_path, pages_data

