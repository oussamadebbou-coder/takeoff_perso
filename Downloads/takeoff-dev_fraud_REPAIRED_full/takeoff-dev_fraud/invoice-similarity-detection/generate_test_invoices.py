#!/usr/bin/env python3
"""
Generate test invoice images for fraud detection testing
Creates a mix of unique and similar (fraudulent) invoices
"""

from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import random
from datetime import datetime, timedelta


def create_invoice_image(
    invoice_number: str,
    company_name: str,
    amount: float,
    date: str,
    filename: str,
    output_dir: Path
):
    """Create a simple invoice image"""
    # Create white background
    width, height = 800, 1000
    image = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(image)

    # Try to use a system font, fallback to default
    try:
        title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 40)
        header_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 24)
        body_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
    except:
        title_font = ImageFont.load_default()
        header_font = ImageFont.load_default()
        body_font = ImageFont.load_default()

    # Draw header box
    draw.rectangle([(0, 0), (width, 120)], fill='#2c3e50')

    # Title
    draw.text((50, 40), "INVOICE", fill='white', font=title_font)

    # Company info
    y_offset = 160
    draw.text((50, y_offset), company_name, fill='#2c3e50', font=header_font)

    y_offset += 60
    draw.text((50, y_offset), f"Invoice #: {invoice_number}", fill='#34495e', font=body_font)

    y_offset += 40
    draw.text((50, y_offset), f"Date: {date}", fill='#34495e', font=body_font)

    # Divider line
    y_offset += 60
    draw.line([(50, y_offset), (width-50, y_offset)], fill='#bdc3c7', width=2)

    # Items section
    y_offset += 40
    draw.text((50, y_offset), "ITEMS", fill='#2c3e50', font=header_font)

    y_offset += 50
    items = [
        ("Consulting Services", 1500.00),
        ("Software License", 800.00),
        ("Support Package", 450.00),
    ]

    for item_name, item_price in items:
        draw.text((50, y_offset), f"• {item_name}", fill='#34495e', font=body_font)
        draw.text((width-200, y_offset), f"${item_price:.2f}", fill='#34495e', font=body_font)
        y_offset += 40

    # Total section
    y_offset += 40
    draw.line([(50, y_offset), (width-50, y_offset)], fill='#bdc3c7', width=2)

    y_offset += 40
    draw.rectangle([(width-350, y_offset-10), (width-50, y_offset+50)], fill='#ecf0f1')
    draw.text((width-330, y_offset), "TOTAL AMOUNT:", fill='#2c3e50', font=header_font)
    draw.text((width-200, y_offset), f"${amount:.2f}", fill='#e74c3c', font=header_font)

    # Footer
    y_offset = height - 100
    draw.text((50, y_offset), "Thank you for your business!", fill='#7f8c8d', font=body_font)
    draw.text((50, y_offset+30), "Payment due within 30 days", fill='#95a5a6', font=body_font)

    # Save
    output_path = output_dir / filename
    image.save(output_path)
    print(f"Created: {filename}")


def main():
    output_dir = Path("test_invoices")
    output_dir.mkdir(exist_ok=True)

    print("Generating test invoices...")
    print("="*60)

    # Generate unique invoices
    companies = [
        "TechCorp Solutions",
        "Global Consulting Inc",
        "Innovation Labs LLC",
        "Digital Services Co",
        "Enterprise Systems Ltd"
    ]

    base_date = datetime(2024, 1, 1)

    # Create 8 unique invoices
    for i in range(8):
        invoice_num = f"INV-{2024}{i+1:04d}"
        company = companies[i % len(companies)]
        amount = random.uniform(1500, 5000)
        date = (base_date + timedelta(days=i*15)).strftime("%Y-%m-%d")

        create_invoice_image(
            invoice_number=invoice_num,
            company_name=company,
            amount=amount,
            date=date,
            filename=f"invoice_{i+1:02d}.png",
            output_dir=output_dir
        )

    print("\nGenerating fraudulent duplicates with minor variations...")
    print("="*60)

    # Create 3 sets of fraudulent invoices (slight variations of invoice_01, invoice_02, invoice_03)
    fraud_sets = [
        {
            'base': 1,
            'variations': [
                ('invoice_01_fraud_a.png', 'INV-20240001', 'TechCorp Solutions', 2750.01, '2024-01-01'),
                ('invoice_01_fraud_b.png', 'INV-20240001', 'TechCorp Solutions', 2751.00, '2024-01-01'),
            ]
        },
        {
            'base': 2,
            'variations': [
                ('invoice_02_fraud_a.png', 'INV-20240002', 'Global Consulting Inc', 3500.50, '2024-01-16'),
            ]
        },
        {
            'base': 3,
            'variations': [
                ('invoice_03_fraud_a.png', 'INV-20240003', 'Innovation Labs LLC', 2200.00, '2024-01-31'),
                ('invoice_03_fraud_b.png', 'INV-20240003', 'Innovation Labs LLC', 2299.99, '2024-01-31'),
            ]
        }
    ]

    for fraud_set in fraud_sets:
        base_num = fraud_set['base']
        print(f"\nFraud set based on invoice_{base_num:02d}:")
        for filename, inv_num, company, amount, date in fraud_set['variations']:
            create_invoice_image(
                invoice_number=inv_num,
                company_name=company,
                amount=amount,
                date=date,
                filename=filename,
                output_dir=output_dir
            )

    print("\n" + "="*60)
    print(f"✅ Test invoice generation complete!")
    print(f"Total invoices created: {len(list(output_dir.glob('*.png')))}")
    print(f"Location: {output_dir.absolute()}")
    print("\nFraud scenarios:")
    print("  • invoice_01 + invoice_01_fraud_a + invoice_01_fraud_b (should cluster)")
    print("  • invoice_02 + invoice_02_fraud_a (should cluster)")
    print("  • invoice_03 + invoice_03_fraud_a + invoice_03_fraud_b (should cluster)")


if __name__ == '__main__':
    main()
