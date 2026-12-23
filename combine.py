"""Combine failed attempts that each fixed something different. Uses sandbox time only."""
import ast,re

def results(out):
    """Test id to pass or fail, from verbose unittest output."""
    return {m[2]:m[3]=='ok' for m in re.finditer(r'(?m)^(\w+) \(([\w.]+)\)(?:\n[^\n]*?)?[^\n]*? \.\.\. (?:[^\n]*?)(ok|FAIL|ERROR)$',out)}

def units(text):
    """Functions and methods with their exact source lines."""
    tree=ast.parse(text)
    lines=text.splitlines(True)
    found={}
    def visit(body,prefix):
        for n in body:
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                start=min([n.lineno]+[d.lineno for d in n.decorator_list])-1
                found[prefix+n.name]=(start,n.end_lineno,''.join(lines[start:n.end_lineno]),isinstance(n,ast.ClassDef))
                if isinstance(n,ast.ClassDef):visit(n.body,prefix+n.name+'.')
    visit(tree.body,'')
    return found

def imports(text):
    lines=text.splitlines(True)
    return [''.join(lines[n.lineno-1:n.end_lineno]) for n in ast.parse(text).body if isinstance(n,(ast.Import,ast.ImportFrom))]

def merge_text(base,mine,other):
    """Take functions the other attempt changed and this one left alone. None if nothing applies."""
    old,a,b=units(base),units(mine),units(other)
    take=[k for k,v in b.items() if not v[3] and (k not in old or old[k][2]!=v[2]) and (k in a)==(k in old) and (k not in a or a[k][2]==old[k][2])]
    # New methods of an existing class need a place to go. Whole new classes come across as one piece.
    new=[k for k,v in b.items() if k not in old and k not in a and '.' not in k]
    replace=[k for k in take if k in a]
    if not replace and not new:return None
    lines=mine.splitlines(True)
    for k in sorted(replace,key=lambda k:-a[k][0]):lines[a[k][0]:a[k][1]]=[b[k][2] if b[k][2].endswith('\n') else b[k][2]+'\n']
    text=''.join(lines)
    if new:
        text=text.rstrip('\n')+'\n'+''.join('\n\n'+b[k][2].rstrip('\n')+'\n' for k in new)
    have=imports(text)
    extra=[x for x in imports(other) if x not in have]
    if extra:
        # After a docstring and __future__ imports.
        at=0
        for n in ast.parse(text).body:
            if (isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant)) or (isinstance(n,ast.ImportFrom) and n.module=='__future__'):at=n.end_lineno
            else:break
        lines=text.splitlines(True)
        lines[at:at]=[x if x.endswith('\n') else x+'\n' for x in extra]
        text=''.join(lines)
    ast.parse(text)
    return text

def merge(files,mine,other):
    out=dict(mine)
    changed=False
    for k,v in other.items():
        if k not in mine:out[k]=v;changed=True
        elif k in files and k.endswith('.py') and mine[k]!=v:
            try:text=merge_text(files[k],mine[k],v)
            except (SyntaxError,ValueError,RecursionError):continue
            if text:out[k]=text;changed=True
    return out if changed else None

def pool(files,attempts,run,limit=12):
    """attempts: (changes, failing project tests). run(changes) -> (passed, failing or None)."""
    attempts=sorted((a for a in attempts if a[1]),key=lambda a:len(a[1]))
    if not attempts:return None
    best,failing=attempts[0]
    seen=set()
    for other,theirs in attempts[1:]:
        # Only an attempt that passes something the best one fails can help.
        if limit<=0 or not failing-theirs:continue
        joined=merge(files,best,other)
        key=repr(sorted(joined.items())) if joined else None
        if not key or key in seen:continue
        seen.add(key)
        limit-=1
        passed,now=run(joined)
        if passed:return joined
        if now is not None and now<failing:best,failing=joined,now
    return None
