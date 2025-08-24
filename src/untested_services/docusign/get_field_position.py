import PyPDF2
import io # Import io

def get_field_position(pdf_data: bytes, target_field_name: str):
    """
    Gets the position (bounding box and page number) of a specific
    form field (tag name) within a PDF from binary data, converting
    coordinates to a top-left origin system.

    Args:
        pdf_data (bytes): The binary content of the PDF file.
        target_field_name (str): The exact name of the form field to find.

    Returns:
        dict: {page: page_number, x: x_top_left, y: y_top_left, width: width, height: height} if found,
               otherwise None.
    """
    print(f"\nSearching for field '{target_field_name}' in PDF data...")
    if not pdf_data:
        print("Error: No PDF data provided.")
        return None

    try:
        # Read PDF from binary data using io.BytesIO
        with io.BytesIO(pdf_data) as file_obj:
            reader = PyPDF2.PdfReader(file_obj)
            
            # Iterate through each page to find the field
            for page_num, page in enumerate(reader.pages):
                # Get page dimensions (using CropBox for visible area)
                page_width = float(page.cropbox.width)
                page_height = float(page.cropbox.height)

                if "/Annots" in page: # Check if the page has annotations (form fields are annotations)
                    for annot in page["/Annots"]:
                        # Get the PDF object for the annotation
                        annot_obj = annot.get_object()
                        
                        # Check if it's a widget annotation and has a field name
                        if "/Subtype" in annot_obj and annot_obj["/Subtype"] == "/Widget":
                            if "/T" in annot_obj: # Field name
                                field_name_in_pdf = annot_obj["/T"]
                                                                
                                # Match if the PDF field name starts with the target name (allows suffixes like _sig_1)
                                if field_name_in_pdf.strip().lower().startswith(target_field_name.strip().lower()):
                                    if "/Rect" in annot_obj: # Bounding box [x1, y1, x2, y2] (left, bottom, right, top)
                                        rect = annot_obj["/Rect"]
                                        x_left_bottom, y_left_bottom, x_right_top, y_right_top = [float(coord) for coord in rect]
                                        
                                        # Convert to top-left origin coordinates
                                        x_top_left = x_left_bottom
                                        y_top_left = page_height - y_right_top # Y from top of page
                                        
                                        width = x_right_top - x_left_bottom
                                        height = y_right_top - y_left_bottom
                                        
                                        print(f"✅ Found '{target_field_name}' on page {page_num + 1} at (top-left) coordinates: ({x_top_left}, {y_top_left}), Width: {width}, Height: {height}")
                                        return {
                                            "page": page_num + 1,
                                            "x": x_top_left,
                                            "y": y_top_left,
                                            "width": width,
                                            "height": height
                                        }
    except Exception as e:
        print(f"Error reading PDF or extracting field info: {e}")
        import traceback
        traceback.print_exc()
        return None

    print(f"❌ Field '{target_field_name}' not found in PDF data.")
    return None
