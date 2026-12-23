"""Release history shared by Discover and the introduction video."""
import re


def public_releases(root):
    releases=[]
    changelog=(root/'CHANGELOG.md').read_text(encoding='utf-8')
    headings=list(re.finditer(r'^#{1,2} (.+)$',changelog,re.M))
    for index,match in enumerate(headings):
        heading=match[1].strip()
        end=headings[index+1].start() if index+1<len(headings) else len(changelog)
        body=changelog[match.end():end]
        sections={}
        title='What changed?'
        for line in body.splitlines():
            line=line.strip()
            if line.startswith('### '):title=line[4:]
            elif line and not line.startswith('#'):sections.setdefault(title,[]).append(line.removeprefix('- '))
        match=re.match(r'^v?(\d+(?:\.\d+)+)',heading,re.I)
        version=tuple(int(part) for part in match[1].split('.')) if match else ()
        label=('V'+heading.lstrip('vV')) if match else heading
        releases.append((version,dict(version=label,sections=sections)))
    releases.sort(key=lambda release:release[0],reverse=True)
    return [entry for _,entry in releases]
