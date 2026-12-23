"""Rank authorized search results only. Identifiers remain literal."""
import re
import unicodedata


def fold(value):
    return ''.join(ch for ch in unicodedata.normalize('NFD',value.casefold())
                   if not unicodedata.combining(ch))


def near(term,word):
    size=len(term)
    if len(word)<size-1:
        return False
    i=0
    while i<min(size,len(word)) and term[i]==word[i]:
        i+=1
    if i==size:
        return True
    def fits(offset,tail):
        return (size>=5 or offset+len(tail)==len(word)) and word.startswith(tail,offset)
    tail=term[i+1:]
    return (fits(i+1,tail) or fits(i,tail) or fits(i+1,term[i:]) or
            (i+1<min(size,len(word)) and term[i:i+2]==word[i:i+2][::-1] and fits(i+2,term[i+2:])))


class Search:
    def __init__(self,query):
        self.terms=fold(query.strip()[:100]).split()
        self.flexible={t for t in self.terms if t.isalpha() and 4<=len(t)<=48}

    def rank(self,text,identifier=''):
        if not self.terms:
            return 0
        text=fold(text)
        score=0
        words=None
        for term in self.terms:
            if term in text or term in identifier.casefold():
                continue
            if term not in self.flexible:
                return None
            if words is None:
                words=re.findall(r'[^\W_]+',text)
            if not any(near(term,w) for w in words):
                return None
            score+=1
        return score

    def ranked(self,values,fields):
        hits=[]
        for value in values:
            score=self.rank(*fields(value))
            if score is not None:
                hits.append((score,value))
        hits.sort(key=lambda hit:hit[0])
        return [v for _,v in hits]

    def supplement(self,exact,candidates,fields,limit):
        # Keep the original uncapped database lookup for literal matches.
        seen={row[0] for row in exact}
        extras=self.ranked((row for row in candidates if row[0] not in seen),fields)
        return (exact+extras)[:limit]
