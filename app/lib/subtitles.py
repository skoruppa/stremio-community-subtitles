import codecs
import zipfile
import os
import tempfile
import chardet
from pysubs2 import SSAFile, load, FormatAutodetectionError
import re
import logging
import aiofiles
from ..lib.ass_to_vtt import convert_ass_file_to_vtt_string, convert_ass_string_to_vtt_string, AssParsingError, VttConversionError

logger = logging.getLogger(__name__)

_NOT_PLAIN_UTF8 = re.compile(rb'\x00|\x1b|~\{')


def detect_encoding(raw_data):
    """Detect the encoding of subtitle data."""
    if not _NOT_PLAIN_UTF8.search(raw_data):
        try:
            raw_data.decode('utf-8')
            return 'utf-8-sig' if raw_data.startswith(codecs.BOM_UTF8) else 'utf-8'
        except UnicodeDecodeError:
            pass

    result = chardet.detect(raw_data)
    encoding = result['encoding']
    confidence = result['confidence']
    
    logger.info(f"Detected encoding: {encoding} with confidence: {confidence}")
    
    # If confidence is low, try common encodings
    if confidence < 0.8:
        common_encodings = [
            'utf-8', 'utf-8-sig',
            'cp1250',       # Polish, Czech, Hungarian
            'cp1251',       # Russian, Bulgarian, Serbian
            'cp1252',       # Western European
            'cp1253',       # Greek
            'cp1254',       # Turkish
            'cp1255',       # Hebrew
            'cp1256',       # Arabic
            'cp874',        # Thai
            'latin1',       # ISO Western
            'iso-8859-1',   # Western European
            'iso-8859-2',   # Central European
            'euc-kr',       # Korean
            'shift_jis',    # Japanese
            'gb2312',       # Chinese Simplified
            'big5',         # Chinese Traditional
        ]
        for enc in common_encodings:
            try:
                raw_data.decode(enc)
                logger.info(f"Successfully decoded with {enc}")
                return enc
            except UnicodeDecodeError:
                continue
    
    return encoding or 'utf-8'


async def convert_to_vtt(file_data, file_extension, encoding=None, fps=None):
    """
    Convert subtitle file to VTT format.
    
    Args:
        file_data: Raw binary data of the subtitle file
        file_extension: File extension (e.g. '.srt', '.ass')
        encoding: Optional encoding to use (None for auto-detection)
        fps: Optional frames per second for frame-based formats
    
    Returns:
        String containing WebVTT content
    """

    if encoding is None:
        encoding = detect_encoding(file_data)
    
    logger.info(f"Converting subtitle with encoding: {encoding}, FPS: {fps}")
    
    # Create a temporary file to work with
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=file_extension)
    temp_file_path = temp_file.name
    
    async with aiofiles.open(temp_file_path, 'wb') as f:
        await f.write(file_data)
    
    try:
        if file_extension.lower() in ('ass', 'ssa'):
            # Use our custom ASS/SSA to VTT converter
            try:
                vtt_content = convert_ass_file_to_vtt_string(temp_file_path, input_encoding=encoding)
                return vtt_content
            except (AssParsingError, VttConversionError) as e:
                logger.error(f"Error converting ASS/SSA to VTT: {e}")
                # Fall back to pysubs2 if our converter fails
                subs = load(temp_file_path, encoding=encoding)
                return subs.to_string('vtt')
        else:
            # For SRT, SUB, etc. use pysubs2
            from pysubs2.exceptions import UnknownFPSError
            try:
                subs = load(temp_file_path, encoding=encoding, fps=fps)
            except FormatAutodetectionError:
                subs = load(temp_file_path, encoding=encoding, fps=fps, format_=file_extension)
            except UnicodeDecodeError:
                # Re-detect encoding and try again
                logger.warning(f"Failed to decode with {encoding}, re-detecting encoding")
                detected_encoding = detect_encoding(file_data)
                if detected_encoding != encoding:
                    logger.info(f"Re-detected encoding: {detected_encoding}")
                    subs = load(temp_file_path, encoding=detected_encoding, fps=fps)
                else:
                    raise
            except UnknownFPSError as e:
                logger.warning(f"MicroDVD file without FPS, using default 23.976: {e}")
                subs = load(temp_file_path, encoding=encoding, fps=23.976)
            return subs.to_string('vtt')
    except Exception as e:
        logger.error(f"Error converting subtitle file: {e}")
        raise
    finally:
        if os.path.exists(temp_file_path):
            os.unlink(temp_file_path)
