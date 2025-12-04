import json
from django.shortcuts import render
import os
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from pdf2image import convert_from_path
from django.conf import settings
from django.core.files.storage import default_storage
from PIL import Image
import uuid
from .models import UploadedPDF,ConvertedImage,HeatmapLegend
import cv2
import numpy as np
from PIL import Image
import os
from django.conf import settings
import pytesseract
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
import json
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from io import BytesIO
from reportlab.pdfgen import canvas
from django.http import JsonResponse
from django.http import HttpResponse
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.graphics.shapes import Drawing, Rect
import hashlib
from . import config
from . logger_function import logger_function



USER_SEARCHES_PATH = os.path.join(os.path.dirname(__file__), 'static','user_searches.json')
REGION_COORDINATES_PATH = os.path.join(os.path.dirname(__file__), 'static', 'region_coordinates.json')
filename=os.path.basename(__file__)[:-3]

def remove_background_and_crop(image_path):
    try:
        """
        Removes the background by making non-map areas transparent and crops to the map area.
        Returns the path to the processed image and logs intermediate steps for debugging.
        """
        # Read the image with alpha channel support
        img = cv2.imread(image_path, cv2.IMREAD_UNCHANGED)
        
        # Add alpha channel if not present
        if img.shape[2] == 3:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
        
        # Convert to grayscale for contour detection
        gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
        
        # Apply GaussianBlur to norture
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        
        # Adaptive thresholding
        thresh = cv2.adaptiveThreshold(blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
                                    cv2.THRESH_BINARY_INV, 11, 2)
        
        # Save thresholded image for debugging
        debug_thresh_path = os.path.join(settings.MEDIA_ROOT, 'debug_thresh.png')
        cv2.imwrite(debug_thresh_path, thresh)
        
        # Find contours
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        if not contours:
            print(f"No contours found in {image_path}")
            return None

        # Get largest contour (map area)
        largest_contour = max(contours, key=cv2.contourArea)
        
        # Create a mask for the map area
        mask = np.zeros_like(img[:, :, 3])  # Alpha channel mask
        cv2.drawContours(mask, [largest_contour], -1, 255, thickness=cv2.FILLED)
        
        # Apply mask to alpha channel (non-map areas become transparent)
        img[:, :, 3] = mask
        
        # Get bounding box for cropping
        x, y, w, h = cv2.boundingRect(largest_contour)
        cropped_image = img[y:y + h, x:x + w]
        
        # Save cropped image for debugging
        debug_cropped_path = os.path.join(settings.MEDIA_ROOT, 'debug_cropped.png')
        cv2.imwrite(debug_cropped_path, cropped_image)
        
        # Convert to PIL for saving
        pil_image = Image.fromarray(cv2.cvtColor(cropped_image, cv2.COLOR_BGRA2RGBA))
        
        # Create output directory
        output_dir = os.path.join(settings.MEDIA_ROOT, 'processed')
        os.makedirs(output_dir, exist_ok=True)
        
        # Save as PNG to preserve transparency
        output_filename = os.path.join(output_dir, os.path.splitext(os.path.basename(image_path))[0] + '.png')
        pil_image.save(output_filename, format='PNG')
        
        return output_filename
    except Exception as e:
        logger_function(filename,e,2)




def extract_legend_and_text(image_path):
    try:
        """
        Extracts the legend and text (e.g., temperature-color mapping) from the image.
        Returns the extracted text and color codes in JSON format.
        """
        # Read the image using OpenCV
        img = cv2.imread(image_path)

        # Convert to grayscale
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # Apply GaussianBlur to smooth the image (helps in OCR)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)

        # Perform OCR to extract text from the image (legend area)
        extracted_text = pytesseract.image_to_string(blurred)

        legend_json=config.LEGEND_PATH
        print(legend_json)
        with open(legend_json) as f:
            data = json.load(f)
        
        for category, color_mappings in data.items():
            if category.lower() in extracted_text.lower():
                return category,color_mappings
        return None,None
    except Exception as e:
        logger_function(filename,e,2)
    
   
def upload_page(request):
    return render(request, 'heatmap/upload.html')


class UploadPDFView(APIView):
    parser_classes = (MultiPartParser, FormParser)
    def post(self, request, *args, **kwargs):
        try:
            pdf_file = request.FILES.get("pdf")
            if not pdf_file:
                return Response({"error": "No PDF uploaded"}, status=400)

            # Calculate SHA-256 hash of the uploaded PDF
            pdf_file.seek(0)
            file_content = pdf_file.read()
            file_hash = hashlib.sha256(file_content).hexdigest()
            pdf_file.seek(0)  # Reset file pointer

            # Check if PDF with the same hash already exists                                                                       
            existing_pdf = UploadedPDF.objects.filter(file_hash=file_hash).first()
        

            if existing_pdf:
                image_urls = []
                for converted_image in existing_pdf.images.all():
                    original_url = f"/media/{converted_image.image.name}"
                    processed=f"/media/{converted_image.processed_image.name}"
                    print(processed)
                    processed_image_url = f"/media/{converted_image.processed_image.name}" if converted_image.processed_image else None

                    image_path = os.path.join(settings.MEDIA_ROOT, converted_image.image.name)
                    category, color_mappings = extract_legend_and_text(image_path)

                    image_urls.append({
                        "original_image_url": original_url,
                        "processed_image_url": processed_image_url,
                        "category": category,
                        "color_mappings": color_mappings
                    })

                print(image_urls)
                return Response({"message": "PDF already exists, returning existing images", "images": image_urls})


            # If PDF is new, proceed with saving and processing
            pdf_filename = default_storage.save(f"uploads/{uuid.uuid4()}_{pdf_file.name}", pdf_file)
            pdf_path = os.path.join(settings.MEDIA_ROOT, pdf_filename)

            # Convert PDF to images
            try:
                images = convert_from_path(pdf_path, poppler_path=r'C:/poppler-24.08.0/Library/bin')
            except Exception as e:
                return Response({"error": f"PDF conversion failed: {str(e)}"}, status=500)

            image_urls = []
            pdf_model = UploadedPDF.objects.create(file=pdf_filename, file_hash=file_hash)
            guid_id = pdf_model.guid_id
            for i, image in enumerate(images):
                image_name = f"converted/{guid_id}_page_{i+1}.jpg"
                image_path = os.path.join(settings.MEDIA_ROOT, image_name)

                os.makedirs(os.path.dirname(image_path), exist_ok=True)
                image.save(image_path, 'JPEG')

                # Apply background removal and cropping
                processed_image_path = remove_background_and_crop(image_path)
                print("P",processed_image_path)
                relative_processed_path = os.path.relpath(processed_image_path, settings.MEDIA_ROOT).replace("\\", "/")
                category, color_mappings = extract_legend_and_text(image_path)

                ConvertedImage.objects.create(
                    pdf=pdf_model,
                    image=image_name,
                    processed_image=relative_processed_path,
                    page_number=i+1
                )

                # Generate URLs for the images
                image_url = f"/media/{image_name}"
                # processed_image_url = f"/media/{processed_image_path.replace(settings.MEDIA_ROOT + '/', '')}"
                from pathlib import Path
                relative_path = Path(processed_image_path).relative_to(settings.MEDIA_ROOT)
                print("relative",relative_path)
                processed_image_url = f"/media/{relative_path.as_posix()}"
                image_urls.append({
                    "original_image_url": image_url,
                    "processed_image_url": processed_image_url,
                    "category": category,
                    "color_mappings": color_mappings
                })

            print(image_urls)

            return Response({"message": "PDF converted", "images": image_urls})
        except Exception as e:
            logger_function(filename,e,2)

def upload_page(request):
    return render(request, 'heatmap/upload.html')


# class GenerateWeatherReport(APIView):
#     def post(self, request, *args, **kwargs):
#         try:
#             # Parse JSON data from the request
#             data = json.loads(request.body)
#             report = data.get("report", [])
#             category = data.get("category", "Unknown")

#             # Create the PDF buffer
#             buffer = BytesIO()
#             doc = SimpleDocTemplate(buffer, pagesize=letter)
#             elements = []

#             # Define styles for the title
#             styles = getSampleStyleSheet()
#             title = Paragraph(f"Weather Report - Category: {category}", styles['Title'])
#             elements.append(title)

#             # Prepare table data
#             table_data = [
#                 ['Region', 'Latitude', 'Longitude', 'Temperature', 'Color']  # Header row
#             ]

#             for entry in report:
#                 # Create a Drawing object for the color box
#                 color_hex = entry.get('color', '#FFFFFF')  # Default to white if missing
#                 # Convert hex to RGB
#                 r = int(color_hex[1:3], 16) / 255.0
#                 g = int(color_hex[3:5], 16) / 255.0
#                 b = int(color_hex[5:7], 16) / 255.0
#                 color = colors.Color(r, g, b)

#                 # Create a 24x24px rectangle (converted to points: 1px ≈ 1pt in reportlab)
#                 drawing = Drawing(24, 24)
#                 rect = Rect(0, 0, 24, 24)
#                 rect.fillColor = color
#                 rect.strokeColor = colors.HexColor('#CCCCCC')  # 1px #ccc border
#                 rect.strokeWidth = 1
#                 drawing.add(rect)

#                 table_data.append([
#                     entry['region'],
#                     str(entry['lat']),
#                     str(entry['lng']),
#                     entry['temperature'],
#                     drawing  # Add Drawing object instead of hex code
#                 ])

#             # Create the table with adjusted column widths
#             table = Table(table_data, colWidths=[150, 80, 80, 100, 30])
#             table.setStyle(TableStyle([
#                 ('BACKGROUND', (0, 0), (-1, 0), colors.grey),  # Header background
#                 ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),  # Header text color
#                 ('ALIGN', (0, 0), (-1, 0), 'CENTER'),  # Center header text
#                 ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),  # Middle-align all cells
#                 ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),  # Bold header
#                 ('FONTSIZE', (0, 0), (-1, -1), 10),  # Font size
#                 ('BOTTOMPADDING', (0, 0), (-1, 0), 12),  # Header padding
#                 ('BACKGROUND', (0, 1), (-1, -1), colors.beige),  # Row background
#                 ('GRID', (0, 0), (-1, -1), 1, colors.black),  # Table grid
#                 ('ALIGN', (-1, 1), (-1, -1), 'CENTER'),  # Center color box column
#             ]))
#             elements.append(table)

#             # Build the PDF
#             doc.build(elements)
#             buffer.seek(0)

#             # Return the PDF as a response
#             response = HttpResponse(content=buffer.getvalue(), content_type='application/pdf')
#             response['Content-Disposition'] = 'attachment; filename="weather_report.pdf"'
#             buffer.close()
#             return response

#         except json.JSONDecodeError:
#             return Response({"error": "Invalid JSON format."}, status=status.HTTP_400_BAD_REQUEST)
#         except Exception as e:
#             print("Exception:", e)
#             return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)



class SaveSearch(APIView):
    def post(self, request, *args, **kwargs):
        try:
            # Parse JSON data from the request
            search_data = json.loads(request.body)

            # Ensure required fields are present
            required_fields = ['region', 'lat', 'lng', 'colorBox', 'temperature']
            if not all(field in search_data for field in required_fields):
                return JsonResponse({"error": "Missing required fields"}, status=status.HTTP_400_BAD_REQUEST)
            region = search_data.get('region')
            if region == 'District not found, State not found':
                return JsonResponse({"message": "Try another search"}, status=status.HTTP_200_OK)
            # Load existing searches or initialize empty list
            if os.path.exists(USER_SEARCHES_PATH):
                with open(USER_SEARCHES_PATH, 'r') as f:
                    searches = json.load(f)
            else:
                searches = []

            # Append new search
            searches.append(search_data)

            # Save to user_searches.json
            with open(USER_SEARCHES_PATH, 'w') as f:
                json.dump(searches, f, indent=2)

            return JsonResponse({"message": "Search saved successfully"}, status=status.HTTP_200_OK)

        except json.JSONDecodeError:
            return JsonResponse({"error": "Invalid JSON format."}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger_function(filename,e,2)
            return JsonResponse({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class GenerateWeatherReport(APIView):
    def post(self, request, *args, **kwargs):
        try:
            # Parse JSON data from the request
            data = json.loads(request.body)
            report = data.get("report", [])
            category = data.get("category", "Unknown")

            # Load default regions from region_coordinates.json
            if os.path.exists(REGION_COORDINATES_PATH):
                with open(REGION_COORDINATES_PATH, 'r') as f:
                    default_regions = json.load(f)
            else:
                default_regions = []

            # Load user searches from user_searches.json
            if os.path.exists(USER_SEARCHES_PATH):
                with open(USER_SEARCHES_PATH, 'r') as f:
                    user_searches = json.load(f)
            else:
                user_searches = []

            # Combine report from request, default regions, and user searches
            combined_report = report + user_searches

            # Create the PDF buffer
            buffer = BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=letter)
            elements = []

            # Define styles for the title
            styles = getSampleStyleSheet()
            title = Paragraph(f"Weather Report - Category: {category}", styles['Title'])
            elements.append(title)

            # Prepare table data
            table_data = [
                ['Region', 'Latitude', 'Longitude', 'Temperature', 'Color']  # Header row
            ]

            for entry in combined_report:
                # Create a Drawing object for the color box
                color_hex = entry.get('colorBox', '#FFFFFF')  # Default to white if missing
                # Convert hex to RGB
                r = int(color_hex[1:3], 16) / 255.0
                g = int(color_hex[3:5], 16) / 255.0
                b = int(color_hex[5:7], 16) / 255.0
                color = colors.Color(r, g, b)

                # Create a 24x24px rectangle
                drawing = Drawing(24, 24)
                rect = Rect(0, 0, 24, 24)
                rect.fillColor = color
                rect.strokeColor = colors.HexColor('#CCCCCC')
                rect.strokeWidth = 1
                drawing.add(rect)

                table_data.append([
                    entry['region'],
                    str(entry['lat']),
                    str(entry['lng']),
                    entry['temperature'],
                    drawing
                ])

            # Create the table with adjusted column widths
            table = Table(table_data, colWidths=[150, 80, 80, 100, 30])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 10),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('ALIGN', (-1, 1), (-1, -1), 'CENTER'),
            ]))
            elements.append(table)

            # Build the PDF
            doc.build(elements)
            buffer.seek(0)

            # Return the PDF as a response
            response = HttpResponse(content=buffer.getvalue(), content_type='application/pdf')
            response['Content-Disposition'] = 'attachment; filename="weather_report.pdf"'
            buffer.close()
            return response

        except json.JSONDecodeError:
            return JsonResponse({"error": "Invalid JSON format."}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger_function(filename,e,2)
            return JsonResponse({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        

class ClearSearches(APIView):
    def post(self, request, *args, **kwargs):
        try:
            request_body = request.body.decode('utf-8') if request.body else '{}'
            print(f"Request body: {request_body}")
        except Exception as e:
            logger_function(filename,e,2)

        try:
            # Write empty array to user_searches.json
            with open(USER_SEARCHES_PATH, 'w') as f:
                json.dump([], f)
            print(f"Successfully cleared {USER_SEARCHES_PATH}")
            return Response(
                {
                    "success": True,
                    "message": "Search history cleared successfully."
                },
                status=status.HTTP_200_OK
            )
        except FileNotFoundError:
            # Create the file with an empty array if it doesn't exist
            try:
                with open(USER_SEARCHES_PATH, 'w') as f:
                    json.dump([], f)
                logger_function(filename,e,2)
                return Response(
                    {
                        "success": True,
                        "message": "Search history file created and cleared successfully."
                    },
                    status=status.HTTP_200_OK
                )
            except Exception as e:
                logger_function(filename,e,2)
                return Response(
                    {
                        "success": False,
                        "error": f"Failed to create search history file: {str(e)}"
                    },
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
        except PermissionError:
            logger_function(filename,e,2)
            return Response(
                {
                    "success": False,
                    "error": "Permission denied to write to search history file."
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
        except Exception as e:
            logger_function(filename,e,2)
            return Response(
                {
                    "success": False,
                    "error": f"Failed to clear search history: {str(e)}"
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )