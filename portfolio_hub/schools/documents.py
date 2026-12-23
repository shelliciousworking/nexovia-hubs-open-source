"""Validate the supported, passive subset of Office Open XML before storing it."""
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile, BadZipFile
from zlib import error as ZlibError
from xml.etree.ElementTree import ParseError
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from PIL import Image
from flask import abort
from werkzeug.utils import secure_filename

MAX_DOCUMENT = 8 * 1024 * 1024


def has_video_track(payload):
    def boxes(start,end):
        while start+8<=end:
            size=int.from_bytes(payload[start:start+4],'big')
            kind=payload[start+4:start+8]
            header=8
            if size==1:
                if start+16>end:raise ValueError
                size=int.from_bytes(payload[start+8:start+16],'big')
                header=16
            elif size==0:size=end-start
            if size<header or start+size>end:raise ValueError
            yield kind,start+header,start+size
            start+=size
        if start!=end:raise ValueError

    try:
        for kind,start,end in boxes(0,len(payload)):
            if kind!=b'moov':continue
            for kind,start,end in boxes(start,end):
                if kind!=b'trak':continue
                for kind,start,end in boxes(start,end):
                    if kind!=b'mdia':continue
                    for kind,start,end in boxes(start,end):
                        if kind==b'hdlr' and end-start>=12 and payload[start+8:start+12]==b'vide':
                            return True
    except ValueError:
        return False
    return False


def read_document(file,max_bytes=MAX_DOCUMENT,allow_video=False):
    if not file or not file.filename:
        return None, None
    filename = secure_filename(file.filename)[:120]
    extension = filename.lower().rsplit('.',1)[-1]
    main = {'docx':'word/document.xml','xlsx':'xl/workbook.xml'}.get(extension)
    if extension=='mp4' and allow_video:
        from portfolio_hub.web.tour import mp4_container
        data=file.stream.read(max_bytes+1)
        if len(data)>max_bytes:abort(413,'This file exceeds your school’s upload limit.')
        if not mp4_container(data) or not has_video_track(data):abort(400,'Choose an MP4 video.')
        return filename,data
    if not main:
        abort(400,'Choose a Word (.docx) or Excel (.xlsx) document.')
    data = file.stream.read(max_bytes+1)
    if len(data)>max_bytes:
        abort(413,'This file exceeds your school’s upload limit.')
    try:
        with ZipFile(BytesIO(data)) as archive:
            parts = archive.infolist()
            names = archive.namelist()
            if (len(parts)>800 or sum(p.file_size for p in parts)>32*1024*1024 or
                len(set(names))!=len(names) or not {main,'[Content_Types].xml','_rels/.rels'} <= set(names)):
                raise ValueError
            for part in parts:
                name = part.filename
                if name.startswith('/') or '\\' in name or '..' in PurePosixPath(name).parts or part.flag_bits & 1:
                    raise ValueError
                if part.is_dir():
                    continue
                content = archive.read(part)
                if name.startswith(('word/media/','xl/media/','docProps/thumbnail.')) and name.lower().endswith(('.png','.jpeg','.jpg')):
                    with Image.open(BytesIO(content)) as image:
                        if image.format not in ('JPEG','PNG') or image.width*image.height>20_000_000:
                            raise ValueError
                        image.verify()
                    continue
                if not name.endswith(('.xml','.rels')):
                    raise ValueError
                if len(content)>4*1024*1024:
                    raise ValueError
                root = fromstring(content,forbid_dtd=True)
                for node in root.iter():
                    tag = node.tag.split('}')[-1]
                    if (node.get('TargetMode','').lower()=='external' or
                        tag in ('object','oleObject','altChunk','fldSimple','instrText','externalLink','ddeLink','webPublishItem','control') or
                        tag=='f' and any(x in (node.text or '').upper() for x in ('[','!DDE','|','HYPERLINK','WEBSERVICE','RTD(','IMAGE('))):
                        raise ValueError
                    content_type = node.get('ContentType','').lower()
                    if any(x in content_type for x in ('macroenabled','activex','vbaproject','oleobject','javascript')):
                        raise ValueError
                if name==main and root.tag.split('}')[-1]!=('document' if extension=='docx' else 'workbook'):
                    raise ValueError
    except (ValueError,TypeError,BadZipFile,ZlibError,RuntimeError,ParseError,DefusedXmlException,OSError,
            Image.DecompressionBombError,NotImplementedError,EOFError):
        abort(400,'Use a standard Word or Excel file with embedded PNG or JPEG images. Remove macros, embedded objects and external links.')
    return filename,data

