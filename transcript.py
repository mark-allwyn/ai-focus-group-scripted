import io
import json
import csv
import re
import html
from datetime import datetime
from typing import List, Dict, Any
import streamlit as st

# Security configuration
MAX_TRANSCRIPT_SIZE = 10_000  # Max rows to prevent memory issues
MAX_FIELD_LENGTH = 5000  # Max length per field

class Transcript:
    def __init__(self):
        self.rows: List[Dict[str, str]] = []
        self.created_at = datetime.now()
        
    def append(self, speaker: str, role: str, text: str, section: str, step_type: str) -> None:
        """Append a new row with input validation and sanitization."""
        # Prevent memory overflow
        if len(self.rows) >= MAX_TRANSCRIPT_SIZE:
            # Remove oldest 10% of rows
            remove_count = MAX_TRANSCRIPT_SIZE // 10
            self.rows = self.rows[remove_count:]
        
        # Sanitize inputs
        sanitized_row = {
            "speaker": self._sanitize_field(str(speaker or "Unknown"))[:100],
            "role": self._sanitize_field(str(role or "unknown"))[:50],
            "text": self._sanitize_field(str(text or ""))[:MAX_FIELD_LENGTH],
            "section": self._sanitize_field(str(section or "Unknown"))[:200],
            "step_type": self._sanitize_field(str(step_type or "unknown"))[:50],
            "timestamp": datetime.now().isoformat()
        }
        
        self.rows.append(sanitized_row)
    
    def _sanitize_field(self, field: str) -> str:
        """Sanitize field content to prevent injection attacks."""
        if not isinstance(field, str):
            field = str(field)
        
        # Remove control characters and excessive whitespace
        field = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', field)
        field = re.sub(r'\s+', ' ', field).strip()
        
        # Prevent CSV injection by escaping dangerous prefixes
        dangerous_prefixes = ['=', '+', '-', '@', '\t', '\r']
        if field and field[0] in dangerous_prefixes:
            field = "'" + field  # Prefix with single quote to make it safe
        
        # Additional CSV injection prevention - escape common attack patterns
        field = field.replace('=HYPERLINK', "'=HYPERLINK")
        field = field.replace('+cmd', "'+cmd")
        field = field.replace('-cmd', "'-cmd")
        field = field.replace('@SUM', "'@SUM")
        
        return field
    
    def get_stats(self) -> Dict[str, Any]:
        """Get transcript statistics."""
        if not self.rows:
            return {"total_rows": 0, "speakers": [], "sections": []}
        
        speakers = list(set(row["speaker"] for row in self.rows))
        sections = list(set(row["section"] for row in self.rows))
        
        return {
            "total_rows": len(self.rows),
            "speakers": speakers,
            "sections": sections,
            "created_at": self.created_at.isoformat()
        }

def _safe_txt_export(transcript: Transcript) -> str:
    """Create safe text export with proper encoding."""
    if not transcript.rows:
        return "# Empty Transcript\n\nNo conversation data available."
    
    lines = ["# Focus Group Transcript"]
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"Total entries: {len(transcript.rows)}")
    lines.append("\n" + "="*50 + "\n")
    
    current_section = ""
    
    for row in transcript.rows:
        # Add section headers
        if row["section"] != current_section:
            current_section = row["section"]
            lines.append(f"\n## {current_section}\n")
        
        # Format each entry safely
        speaker = html.escape(row["speaker"])
        text = html.escape(row["text"])
        lines.append(f"{speaker}: {text}")
    
    return "\n".join(lines)

def _safe_json_export(transcript: Transcript) -> str:
    """Create safe JSON export with metadata."""
    export_data = {
        "metadata": {
            "generated_at": datetime.now().isoformat(),
            "transcript_created_at": transcript.created_at.isoformat(),
            "total_entries": len(transcript.rows),
            "app_version": "PersonasV2-Secure"
        },
        "statistics": transcript.get_stats(),
        "transcript": transcript.rows
    }
    
    return json.dumps(export_data, ensure_ascii=False, indent=2)

def _safe_csv_export(transcript: Transcript) -> str:
    """Create safe CSV export with proper escaping."""
    if not transcript.rows:
        return "speaker,role,text,section,step_type,timestamp\n# No data available\n"
    
    output = io.StringIO()
    
    # Use strict CSV writer with proper quoting
    writer = csv.DictWriter(
        output, 
        fieldnames=["speaker", "role", "text", "section", "step_type", "timestamp"],
        quoting=csv.QUOTE_ALL,  # Quote all fields for safety
        escapechar='\\',  # Escape character for dangerous content
        lineterminator='\n'  # Consistent line endings
    )
    
    # Write header with metadata comment
    output.write(f"# Focus Group Transcript CSV Export\n")
    output.write(f"# Generated: {datetime.now().isoformat()}\n")
    output.write(f"# Total entries: {len(transcript.rows)}\n")
    
    writer.writeheader()
    
    # Write data with additional safety checks
    for row in transcript.rows:
        try:
            # Double-check each field before writing
            safe_row = {}
            for key, value in row.items():
                if key in writer.fieldnames:
                    # Additional CSV injection protection
                    safe_value = str(value).replace('"', '""')  # Escape quotes
                    safe_row[key] = safe_value
            writer.writerow(safe_row)
        except Exception as e:
            # Skip problematic rows but log the issue
            output.write(f"# Error in row: {str(e)[:100]}\n")
            continue
    
    return output.getvalue()

def export_buttons(transcript: Transcript) -> None:
    """Render export buttons with security enhancements."""
    if not transcript.rows:
        st.info("📝 No transcript data available yet. Run a session to generate content.")
        return
    
    stats = transcript.get_stats()
    st.caption(f"📊 Transcript: {stats['total_rows']} entries from {len(stats['speakers'])} speakers across {len(stats['sections'])} sections")
    
    # Check for large transcripts
    if len(transcript.rows) > 1000:
        st.warning(f"⚠️ Large transcript ({len(transcript.rows)} entries). Export may take a moment.")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        try:
            txt_content = _safe_txt_export(transcript)
            st.download_button(
                "📄 Export TXT",
                txt_content,
                file_name=f"transcript_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
                mime="text/plain",
                use_container_width=True,
                key="export_txt_secure",
                help="Plain text format with section headers"
            )
        except Exception as e:
            st.error(f"TXT export failed: {str(e)[:100]}")
    
    with col2:
        try:
            json_content = _safe_json_export(transcript)
            st.download_button(
                "📋 Export JSON",
                json_content,
                file_name=f"transcript_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                mime="application/json",
                use_container_width=True,
                key="export_json_secure",
                help="Structured data with metadata and statistics"
            )
        except Exception as e:
            st.error(f"JSON export failed: {str(e)[:100]}")
    
    with col3:
        try:
            csv_content = _safe_csv_export(transcript)
            st.download_button(
                "📊 Export CSV",
                csv_content,
                file_name=f"transcript_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv",
                use_container_width=True,
                key="export_csv_secure",
                help="Spreadsheet format with injection protection"
            )
        except Exception as e:
            st.error(f"CSV export failed: {str(e)[:100]}")
