"""Compact, deterministic text edits for expensive out-of-core decoding."""
import ast
import difflib
import hashlib
import json
import re

RULE = ('Return only JSON. For existing files use {"file.py":[{"old":"exact unique source",'
        '"new":"replacement"}]}. Each old must occur once in original text. No overlapping '
        'edits. For new files use {"new.py":"full source"}. Keep tests intact. Include tests '
        'for new behavior. No markdown or deletion of files.')

def unique_pairs(pairs):
    out={}
    for key,value in pairs:
        if key in out:raise ValueError('Duplicate key '+key[:100])
        out[key]=value
    return out

def parse(raw,files,compact):
    """Exact reading first. A slip in the format is repaired only when one place in the file fits."""
    try:return strict(raw,files,compact)
    except ValueError as err:
        if not compact:raise
        try:return strict(json.dumps(repair(raw,files)),files,True)
        except (ValueError,TypeError,KeyError,RecursionError):raise err from None

NAME=r'"([\w./-]+\.\w+)"\s*:\s*'

def loose(body):
    """One JSON string whose inner quotes or backslashes may be unescaped."""
    body=re.sub(r'\\(?!["\\/bfnrtu])',r'\\\\',body)
    text=json.loads('"'+re.sub(r'((?:^|[^\\])(?:\\\\)*)"',r'\1\\"',re.sub(r'(?<!\\)"(?=")','\\"',body))+'"',strict=False)
    # A single backslash before b or f reads as a control character, never real source.
    if re.search(r'[\x00-\x08\x0b-\x1f]',text):raise ValueError('Control character')
    return text

def salvage(raw):
    """Reads our two known shapes by their keys. Every character must belong to one of them."""
    s=raw[raw.find('{')+1:raw.rfind('}')].strip()
    data={}
    while s:
        m=re.match(NAME,s)
        if not m or m[1] in data:raise ValueError('Unknown shape')
        name,s=m[1],s[m.end():]
        if s[:1]=='[':
            s=s[1:]
            data[name]=[]
            while True:
                m=re.match(r'(?s)\s*\{\s*"old"\s*:\s*"(.*?)"\s*,\s*"new"\s*:\s*"(.*?)"\s*\}\s*(?:(,)(?=\s*\{\s*"old")|\]\s*(?=$|,\s*'+NAME+'))',s)
                if not m or len(data[name])>32:raise ValueError('Unknown shape')
                data[name].append(dict(old=loose(m[1]),new=loose(m[2])))
                s=s[m.end():]
                if not m[3]:break
        else:
            m=re.match(r'(?s)"(.*?)"\s*(?=$|,\s*'+NAME+r'[\["])',s)
            if not m:raise ValueError('Unknown shape')
            data[name]=loose(m[1])
            s=s[m.end():]
        if s:s=s[1:].strip()
    return data

def indent(line):return len(line)-len(line.lstrip())

def repair(raw,files):
    """Accepts text around the JSON, real newlines in strings, and old text that differs only in outer spaces."""
    try:data=json.loads(raw[raw.find('{'):raw.rfind('}')+1],strict=False,object_pairs_hook=unique_pairs)
    except json.JSONDecodeError:data=salvage(raw)
    for name,operations in data.items():
        if name not in files and name.endswith('.py') and isinstance(operations,str):
            try:ast.parse(operations)
            except SyntaxError:raise ValueError('Repair is not valid Python') from None
        if name not in files or not isinstance(operations,list):continue
        text=files[name]
        lines=text.split('\n')
        for op in operations:
            if op['old'] in text:continue
            if '\t' in text or '\t' in op['old']+op['new']:raise ValueError('Tabs')
            old=op['old'].strip('\n').split('\n')
            new=op['new'].strip('\n').split('\n')
            bare=[x.strip() for x in old]
            n=len(old)
            hits=[i for i in range(len(lines)-n+1) if [x.strip() for x in lines[i:i+n]]==bare]
            if len(hits)!=1 or not any(bare):raise ValueError('No single place fits')
            i=hits[0]
            # Copied lines take the file's own text. New lines keep their offset from the copied line above.
            pair={}
            for m in difflib.SequenceMatcher(None,bare,[x.strip() for x in new],False).get_matching_blocks():
                pair.update({m.b+z:m.a+z for z in range(m.size)})
            shift=next(indent(lines[i+q])-indent(old[q]) for q,x in enumerate(bare) if x)
            out=[]
            for z,x in enumerate(new):
                if z in pair:
                    q=pair[z]
                    out.append(lines[i+q])
                    if bare[q]:shift=indent(lines[i+q])-indent(old[q])
                elif not x.strip():out.append('')
                elif n==len(new) and bare[z]:out.append(' '*max(0,indent(x)+indent(lines[i+z])-indent(old[z]))+x.lstrip())
                else:out.append(' '*max(0,indent(x)+shift)+x.lstrip())
            op.update(old='\n'.join(lines[i:i+n]),new='\n'.join(out))
            if text.count(op['old'])!=1:raise ValueError('No single place fits')
        if name.endswith('.py'):
            # A guess about spacing must leave valid Python.
            try:
                ast.parse(text)
                ast.parse(strict(json.dumps({name:operations}),{name:text},True)[name])
            except (SyntaxError,KeyError):raise ValueError('Repair is not valid Python') from None
    return data

def strict(raw,files,compact):
    fence=chr(96)*3
    data=json.loads(re.sub(r'^'+fence+r'(?:json)?\s*|\s*'+fence+'$','',raw.strip()),
                    object_pairs_hook=unique_pairs)
    if not isinstance(data,dict) or not 1<=len(data)<=24:
        raise ValueError('Expected 1–24 files')
    changes={}
    for name,operations in data.items():
        if not compact or name not in files:
            if not isinstance(operations,str) or not operations.strip():
                raise ValueError('Expected complete nonempty file text for '+name)
            changes[name]=operations
            continue
        if not isinstance(operations,list) or not 1<=len(operations)<=32:
            raise ValueError('Existing file requires a list of old/new replacements: '+name)
        text=files[name]
        spans=[]
        for op in operations:
            if not isinstance(op,dict) or set(op)!={'old','new'}:
                raise ValueError('Expected exactly old and new for '+name)
            old,new=op['old'],op['new']
            if not isinstance(old,str) or not isinstance(new,str) or not old.strip():
                raise ValueError('Invalid replacement for '+name)
            start=text.find(old)
            if start<0:raise ValueError('Source did not match '+name+' exactly')
            if text.find(old,start+1)>=0:raise ValueError('Use more surrounding context in '+name)
            spans.append((start,start+len(old),new))
        parts=[]
        cursor=0
        for start,end,new in sorted(spans):
            if start<cursor:raise ValueError('Overlapping edits in '+name)
            parts.extend((text[cursor:start],new))
            cursor=end
        updated=''.join(parts)+text[cursor:]
        if not updated.strip():raise ValueError('Cannot empty '+name)
        if updated!=text:changes[name]=updated
    if not changes:raise ValueError('No changes found')
    return changes

def versions(files,changes):
    return {k:hashlib.sha256(files[k].encode()).hexdigest() if k in files else None for k in changes}
