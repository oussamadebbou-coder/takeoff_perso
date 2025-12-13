#!/usr/bin/env python3
"""
Generate diverse test invoice images for fraud detection testing
Creates multiple distinct templates with some fraudulent duplicates
"""

from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import random
from datetime import datetime, timedelta


def get_fonts():
    """Try to load system fonts, fallback to default"""
    try:
        title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 40)
        header_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 24)
        body_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
        return title_font, header_font, body_font
    except:
        font = ImageFont.load_default()
        return font, font, font


def create_modern_template(invoice_number, company_name, amount, date, filename, output_dir):
    """Modern template with side header"""
    width, height = 800, 1000
    image = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(image)
    title_font, header_font, body_font = get_fonts()

    # Left sidebar
    draw.rectangle([(0, 0), (200, height)], fill='#3498db')

    # Company name vertical
    draw.text((30, 50), company_name[:15], fill='white', font=body_font)
    draw.text((30, 150), "INVOICE", fill='white', font=header_font)

    # Main content area
    x_offset = 250
    y_offset = 100

    draw.text((x_offset, y_offset), f"Invoice #: {invoice_number}", fill='#2c3e50', font=body_font)
    y_offset += 40
    draw.text((x_offset, y_offset), f"Date: {date}", fill='#7f8c8d', font=body_font)

    y_offset += 100
    draw.text((x_offset, y_offset), "BILL TO:", fill='#3498db', font=header_font)
    y_offset += 50
    draw.text((x_offset, y_offset), "Client Company Ltd", fill='#34495e', font=body_font)

    y_offset += 100
    draw.line([(x_offset, y_offset), (width-50, y_offset)], fill='#3498db', width=3)
    y_offset += 40

    # Items
    items = [("Services Rendered", 1800.00), ("Additional Work", 950.00)]
    for item, price in items:
        draw.text((x_offset, y_offset), item, fill='#34495e', font=body_font)
        draw.text((width-200, y_offset), f"${price:.2f}", fill='#34495e', font=body_font)
        y_offset += 35

    # Total
    y_offset += 50
    draw.rectangle([(x_offset, y_offset), (width-50, y_offset+60)], fill='#3498db')
    draw.text((x_offset+20, y_offset+15), "TOTAL:", fill='white', font=header_font)
    draw.text((width-200, y_offset+15), f"${amount:.2f}", fill='white', font=header_font)

    output_path = output_dir / filename
    image.save(output_path)
    print(f"Created (Modern): {filename}")


def create_classic_template(invoice_number, company_name, amount, date, filename, output_dir):
    """Classic centered template"""
    width, height = 800, 1000
    image = Image.new('RGB', (width, height), '#f8f9fa')
    draw = ImageDraw.Draw(image)
    title_font, header_font, body_font = get_fonts()

    # Header box
    draw.rectangle([(50, 50), (width-50, 150)], fill='#2c3e50', outline='#1a1a1a', width=3)
    draw.text((width//2-80, 85), "INVOICE", fill='white', font=title_font)

    # Company info centered
    y_offset = 200
    draw.text((width//2-100, y_offset), company_name, fill='#2c3e50', font=header_font)

    y_offset += 80
    draw.rectangle([(100, y_offset), (width-100, y_offset+100)], outline='#2c3e50', width=2)

    y_offset += 20
    draw.text((120, y_offset), f"Invoice Number:", fill='#2c3e50', font=body_font)
    draw.text((400, y_offset), invoice_number, fill='#2c3e50', font=body_font)
    y_offset += 40
    draw.text((120, y_offset), f"Date:", fill='#2c3e50', font=body_font)
    draw.text((400, y_offset), date, fill='#2c3e50', font=body_font)

    # Items table
    y_offset += 100
    draw.text((120, y_offset), "Description", fill='#2c3e50', font=header_font)
    draw.text((width-250, y_offset), "Amount", fill='#2c3e50', font=header_font)
    y_offset += 40
    draw.line([(100, y_offset), (width-100, y_offset)], fill='#2c3e50', width=2)

    y_offset += 30
    items = [("Professional Services", 2100.00), ("Materials", 450.00), ("Delivery", 200.00)]
    for item, price in items:
        draw.text((120, y_offset), item, fill='#34495e', font=body_font)
        draw.text((width-250, y_offset), f"${price:.2f}", fill='#34495e', font=body_font)
        y_offset += 35

    y_offset += 30
    draw.line([(100, y_offset), (width-100, y_offset)], fill='#2c3e50', width=2)
    y_offset += 30
    draw.text((width-400, y_offset), "TOTAL:", fill='#2c3e50', font=header_font)
    draw.text((width-250, y_offset), f"${amount:.2f}", fill='#e74c3c', font=header_font)

    output_path = output_dir / filename
    image.save(output_path)
    print(f"Created (Classic): {filename}")


def create_minimal_template(invoice_number, company_name, amount, date, filename, output_dir):
    """Minimal clean template"""
    width, height = 800, 1000
    image = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(image)
    title_font, header_font, body_font = get_fonts()

    y_offset = 80

    # Simple header
    draw.text((50, y_offset), "Invoice", fill='#2c3e50', font=title_font)
    draw.text((width-300, y_offset+10), invoice_number, fill='#95a5a6', font=body_font)

    y_offset += 100
    draw.text((50, y_offset), company_name, fill='#34495e', font=header_font)
    y_offset += 40
    draw.text((50, y_offset), date, fill='#7f8c8d', font=body_font)

    y_offset += 120

    # Simple line items
    items = [("Consulting Fee", 3200.00), ("Expenses", 380.00)]
    for item, price in items:
        draw.text((50, y_offset), item, fill='#2c3e50', font=body_font)
        draw.text((width-200, y_offset), f"${price:.2f}", fill='#2c3e50', font=body_font)
        y_offset += 45
        draw.line([(50, y_offset), (width-50, y_offset)], fill='#ecf0f1', width=1)
        y_offset += 20

    # Total
    y_offset += 30
    draw.line([(50, y_offset), (width-50, y_offset)], fill='#34495e', width=3)
    y_offset += 30
    draw.text((width-400, y_offset), "Amount Due:", fill='#2c3e50', font=header_font)
    draw.text((width-200, y_offset), f"${amount:.2f}", fill='#e74c3c', font=header_font)

    output_path = output_dir / filename
    image.save(output_path)
    print(f"Created (Minimal): {filename}")


def main():
    output_dir = Path("test_invoices")
    output_dir.mkdir(exist_ok=True)

    # Clear existing files
    for f in output_dir.glob("*.png"):
        f.unlink()

    print("Generating diverse test invoices...")
    print("="*60)

    base_date = datetime(2024, 1, 1)

    # Template 1: Modern (5 invoices, 2 fraudulent duplicates)
    print("\n--- Modern Template ---")
    create_modern_template("INV-M-001", "TechCorp Inc", 2750.00, "2024-01-15", "modern_01.png", output_dir)
    create_modern_template("INV-M-002", "DataSys Ltd", 3890.50, "2024-01-20", "modern_02.png", output_dir)
    create_modern_template("INV-M-003", "CloudNet Co", 1950.00, "2024-01-25", "modern_03.png", output_dir)

    # Fraudulent duplicates of modern_01 (slight variations)
    create_modern_template("INV-M-001", "TechCorp Inc", 2751.00, "2024-01-15", "modern_01_fraud_a.png", output_dir)
    create_modern_template("INV-M-001", "TechCorp Inc", 2749.99, "2024-01-15", "modern_01_fraud_b.png", output_dir)

    # Template 2: Classic (5 invoices, 2 fraudulent duplicates)
    print("\n--- Classic Template ---")
    create_classic_template("INV-C-001", "Global Services", 2750.00, "2024-02-01", "classic_01.png", output_dir)
    create_classic_template("INV-C-002", "Enterprise Co", 4200.00, "2024-02-05", "classic_02.png", output_dir)
    create_classic_template("INV-C-003", "BizSolutions", 1850.00, "2024-02-10", "classic_03.png", output_dir)

    # Fraudulent duplicates of classic_02
    create_classic_template("INV-C-002", "Enterprise Co", 4199.50, "2024-02-05", "classic_02_fraud_a.png", output_dir)
    create_classic_template("INV-C-002", "Enterprise Co", 4200.25, "2024-02-05", "classic_02_fraud_b.png", output_dir)

    # Template 3: Minimal (4 invoices, 1 fraudulent duplicate)
    print("\n--- Minimal Template ---")
    create_minimal_template("INV-MIN-001", "Acme Corp", 3580.00, "2024-03-01", "minimal_01.png", output_dir)
    create_minimal_template("INV-MIN-002", "Phoenix LLC", 2900.00, "2024-03-05", "minimal_02.png", output_dir)
    create_minimal_template("INV-MIN-003", "Vertex Inc", 4100.00, "2024-03-10", "minimal_03.png", output_dir)

    # Fraudulent duplicate of minimal_03
    create_minimal_template("INV-MIN-003", "Vertex Inc", 4099.75, "2024-03-10", "minimal_03_fraud.png", output_dir)

    print("\n" + "="*60)
    print(f"✅ Diverse test invoice generation complete!")
    print(f"Total invoices created: {len(list(output_dir.glob('*.png')))}")
    print(f"Location: {output_dir.absolute()}")
    print("\nExpected fraud clusters:")
    print("  • modern_01 + modern_01_fraud_a + modern_01_fraud_b (3 documents)")
    print("  • classic_02 + classic_02_fraud_a + classic_02_fraud_b (3 documents)")
    print("  • minimal_03 + minimal_03_fraud (2 documents)")
    print("\nExpected isolated documents: 7")


if __name__ == '__main__':
    main()
