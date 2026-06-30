import io
from datetime import datetime
from sqlalchemy.orm import Session
from sqlalchemy import func

from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

from database.models import Telemetry, ValidationResult, Alert

def generate_pdf_report(db: Session, vehicle_id: str) -> io.BytesIO:
    """
    Generates a professional PDF report for a vehicle's telemetry and validation history.
    Returns a BytesIO stream containing the PDF data.
    """
    # 1. Query Data from Database
    telemetry_records = db.query(Telemetry).filter(Telemetry.vehicle_id == vehicle_id).order_by(Telemetry.timestamp.desc()).all()
    total_packets = len(telemetry_records)

    if total_packets == 0:
        # Generate an empty report if no records found
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        styles = getSampleStyleSheet()
        story = [
            Paragraph("Vehicle Telemetry Validation Report", styles['Title']),
            Spacer(1, 20),
            Paragraph(f"No telemetry data found for vehicle ID: {vehicle_id}", styles['Heading3'])
        ]
        doc.build(story)
        buffer.seek(0)
        return buffer

    # Calculate validation statistics
    valid_count = db.query(func.count(Telemetry.id)).join(ValidationResult).filter(
        Telemetry.vehicle_id == vehicle_id,
        ValidationResult.is_valid == True
    ).scalar() or 0
    
    invalid_count = total_packets - valid_count
    pass_rate = (valid_count / total_packets) * 100 if total_packets > 0 else 0.0

    # Calculate telemetry statistics
    avg_speed = db.query(func.avg(Telemetry.speed_kmh)).filter(Telemetry.vehicle_id == vehicle_id).scalar() or 0.0
    max_speed = db.query(func.max(Telemetry.speed_kmh)).filter(Telemetry.vehicle_id == vehicle_id).scalar() or 0.0
    avg_temp = db.query(func.avg(Telemetry.motor_temp_c)).filter(Telemetry.vehicle_id == vehicle_id).scalar() or 0.0
    min_battery = db.query(func.min(Telemetry.battery_pct)).filter(Telemetry.vehicle_id == vehicle_id).scalar() or 0.0

    # Query Alerts
    alerts = db.query(Alert).filter(Alert.vehicle_id == vehicle_id).order_by(Alert.created_at.desc()).limit(15).all()
    active_alerts_count = db.query(func.count(Alert.id)).filter(
        Alert.vehicle_id == vehicle_id,
        Alert.is_resolved == False
    ).scalar() or 0

    # 2. Build the PDF Document
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=40,
        leftMargin=40,
        topMargin=40,
        bottomMargin=40
    )
    
    styles = getSampleStyleSheet()
    
    # Custom styles
    title_style = ParagraphStyle(
        'ReportTitle',
        parent=styles['Title'],
        fontName='Helvetica-Bold',
        fontSize=24,
        leading=28,
        textColor=colors.HexColor("#1A365D"),
        alignment=0, # Left-aligned
        spaceAfter=15
    )
    
    section_heading = ParagraphStyle(
        'SectionHeading',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=14,
        leading=18,
        textColor=colors.HexColor("#2B6CB0"),
        spaceBefore=15,
        spaceAfter=8,
        keepWithNext=True
    )

    body_style = styles['BodyText']

    story = []

    # Title and Metadata
    story.append(Paragraph("Telemetry Validation Report", title_style))
    
    metadata_data = [
        [Paragraph(f"<b>Vehicle ID:</b> {vehicle_id}", body_style), 
         Paragraph(f"<b>Generated At:</b> {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}", body_style)],
        [Paragraph(f"<b>Total Packets:</b> {total_packets}", body_style), 
         Paragraph(f"<b>Validation Pass Rate:</b> {pass_rate:.2f}%", body_style)]
    ]
    metadata_table = Table(metadata_data, colWidths=[250, 250])
    metadata_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
    ]))
    story.append(metadata_table)
    story.append(Spacer(1, 15))

    # --- SECTION 1: PERFORMANCE SUMMARY ---
    story.append(Paragraph("Performance Summary", section_heading))
    summary_data = [
        ["Metric", "Value"],
        ["Average Speed", f"{avg_speed:.2f} km/h"],
        ["Maximum Speed", f"{max_speed:.2f} km/h"],
        ["Average Motor Temp", f"{avg_temp:.2f} °C"],
        ["Minimum Battery State", f"{min_battery:.2f}%"],
        ["Valid Packets", f"{valid_count} / {total_packets}"],
        ["Invalid Packets (Flagged)", f"{invalid_count} / {total_packets}"],
    ]
    summary_table = Table(summary_data, colWidths=[250, 250])
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (1,0), colors.HexColor("#2B6CB0")),
        ('TEXTCOLOR', (0,0), (1,0), colors.whitesmoke),
        ('FONTNAME', (0,0), (1,0), 'Helvetica-Bold'),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.HexColor("#F7FAFC"), colors.white]),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#E2E8F0")),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 15))

    # --- SECTION 2: ALERTS ---
    story.append(Paragraph(f"System Alerts (Active: {active_alerts_count})", section_heading))
    
    if not alerts:
        story.append(Paragraph("No alerts recorded for this vehicle.", body_style))
    else:
        alert_rows = [["Timestamp", "Type", "Severity", "Message", "Status"]]
        for alert in alerts:
            status = "Resolved" if alert.is_resolved else "ACTIVE"
            alert_rows.append([
                alert.created_at.strftime('%m-%d %H:%M:%S'),
                alert.alert_type,
                alert.severity,
                Paragraph(alert.message, body_style),
                status
            ])
            
        alert_table = Table(alert_rows, colWidths=[80, 90, 60, 200, 70])
        alert_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#D69E2E")),
            ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
            ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
            ('TOPPADDING', (0,0), (-1,-1), 5),
            ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.HexColor("#FFFDF5"), colors.white]),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#FEFCBF")),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ]))
        story.append(alert_table)

    # Build the document
    doc.build(story)
    buffer.seek(0)
    return buffer
