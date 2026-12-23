"""Access rules for optional portfolio file downloads."""
import re

PDF=re.compile(r'/media/pdf/[a-f0-9]{40}\.pdf')


def valid_document(document):
    return (isinstance(document,dict) and set(document)=={'file','allowDownload'}
            and isinstance(document['file'],str) and (not document['file'] or PDF.fullmatch(document['file']))
            and type(document['allowDownload']) is bool)


def allowed(portfolio,url):
    hidden=portfolio.get('hiddenSections',[])
    if portfolio.get('modules',{}).get('certs') and 'certs' not in hidden:
        if any(cert.get('file')==url and cert.get('allowDownload',True) for cert in portfolio.get('certs',[])):
            return True
    for section in portfolio.get('customSections',[]):
        if section.get('private',True) or section['id'] in hidden:
            continue
        document=section.get('document',{})
        ftc=section.get('ftcTeam',{})
        if document.get('file')==url and document.get('allowDownload'):
            return True
        if ftc.get('pdf')==url and ftc.get('allowDownload'):
            return True
        if section.get('allowDownload') and any(v.get('image')==url for v in section.get('versions',[])):
            return True
    return False
