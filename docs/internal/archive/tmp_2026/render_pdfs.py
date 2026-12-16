"""
Renders PDF files to PNG images using PyMuPDF (fitz) or pdf2image/pypdfium2.
"""
import sys

def convert_pdf_to_images():
    try:
        import fitz  # PyMuPDF
        print("Using fitz (PyMuPDF) to render PDFs...")

        for pdf_path, prefix in [
            ("tmp/test_alert_report.pdf", "alert_report_page"),
            ("tmp/test_case_5_report.pdf", "case_report_page"),
        ]:
            try:
                doc = fitz.open(pdf_path)
                for i, page in enumerate(doc):
                    pix = page.get_pixmap(dpi=150)
                    out_img = f"C:/Users/VATTIKUTI UDAY KIRAN/.gemini/antigravity/brain/b3500a40-52fb-4426-8dd4-a38a59aa580d/{prefix}_{i+1}.png"
                    pix.save(out_img)
                    print(f"  Rendered {pdf_path} page {i+1} -> {out_img}")
            except Exception as e:
                print(f"  Error rendering {pdf_path}: {e}")
        return
    except ImportError:
        pass

    try:
        from pdf2image import convert_from_path
        print("Using pdf2image to render PDFs...")
        for pdf_path, prefix in [
            ("tmp/test_alert_report.pdf", "alert_report_page"),
            ("tmp/test_case_5_report.pdf", "case_report_page"),
        ]:
            images = convert_from_path(pdf_path)
            for i, img in enumerate(images):
                out_img = f"C:/Users/VATTIKUTI UDAY KIRAN/.gemini/antigravity/brain/b3500a40-52fb-4426-8dd4-a38a59aa580d/{prefix}_{i+1}.png"
                img.save(out_img, "PNG")
                print(f"  Rendered {pdf_path} page {i+1} -> {out_img}")
        return
    except Exception as e:
        print(f"pdf2image fallback failed: {e}")

    try:
        import pypdfium2
        print("Using pypdfium2 to render PDFs...")
        for pdf_path, prefix in [
            ("tmp/test_alert_report.pdf", "alert_report_page"),
            ("tmp/test_case_5_report.pdf", "case_report_page"),
        ]:
            pdf = pypdfium2.PdfDocument(pdf_path)
            for i, page in enumerate(pdf):
                image = page.render(scale=2).to_pil()
                out_img = f"C:/Users/VATTIKUTI UDAY KIRAN/.gemini/antigravity/brain/b3500a40-52fb-4426-8dd4-a38a59aa580d/{prefix}_{i+1}.png"
                image.save(out_img)
                print(f"  Rendered {pdf_path} page {i+1} -> {out_img}")
        return
    except Exception as e:
        print(f"pypdfium2 fallback failed: {e}")

    print("No PDF renderer module installed; attempting pip install pymupdf...")

if __name__ == "__main__":
    convert_pdf_to_images()
