# -*- coding: utf-8 -*-
import re, time, urllib.parse

D36 = '0123456789abcdefghijklmnopqrstuvwxyz'

def _esc(n, a):
    head = '' if n < a else _esc(n // a, a)
    r = n % a
    return head + (chr(r + 29) if r > 35 else D36[r])

def unpack(src):
    """ckin/packer 解包：eval(function(p,a,c,k,e,d){...}('body',a,c,'k1|k2'.split('|'),0,{}))"""
    if 'eval(function(p,a,c,k,e,d)' not in src:
        return src
    m = re.search(r"\}\('(.*?)',(\d+),(\d+),'(.*?)'\.split\('\|'\)", src, re.S)
    if not m:
        return src
    body, a, c, kws = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
    body = body.replace('\\\\', '\\')
    k = kws.split('|')
    for i in range(c - 1, -1, -1):
        w = k[i] if i < len(k) and k[i] else _esc(i, a)
        body = re.sub(r'\b' + re.escape(_esc(i, a)) + r'\b', w.replace('\\', '\\\\'), body)
    return body

def _pairs(s, i):
    """s[i]=='(' 返回匹配的 ')' 下标"""
    d = 0; q = None
    while i < len(s):
        ch = s[i]
        if q:
            if ch == '\\': i += 2; continue
            if ch == q: q = None
        else:
            if ch in '"\'': q = ch
            elif ch == '(': d += 1
            elif ch == ')':
                d -= 1
                if d == 0: return i
        i += 1
    return -1

def eval_concat(expr):
    """求值 "a"+encodeURIComponent("b")+"c"+parseInt((new Date()).getTime()/1000/1800)"""
    out = []; i = 0; n = len(expr)
    while i < n:
        ch = expr[i]
        if ch == '"':
            j = i + 1; buf = []
            while j < n and expr[j] != '"':
                if expr[j] == '\\': buf.append(expr[j + 1]); j += 2
                else: buf.append(expr[j]); j += 1
            out.append(''.join(buf)); i = j + 1
        elif expr.startswith('encodeURIComponent(', i):
            k = i + len('encodeURIComponent')
            e = _pairs(expr, k)
            inner = expr[k + 1:e].strip()
            if inner.startswith('"') and inner.endswith('"'):
                inner = inner[1:-1].replace('\\"', '"').replace('\\\\', '\\')
            out.append(urllib.parse.quote(inner, safe="-_.!~*'()"))
            i = e + 1
        elif expr.startswith('parseInt(', i):
            e = _pairs(expr, i + len('parseInt'))
            out.append(str(int(time.time() // 1800)))
            i = e + 1
        elif ch == "'":
            j = i + 1
            while j < n and expr[j] != "'": j += 1
            out.append(expr[i + 1:j]); i = j + 1
        elif ch in ' '+'\n':
            i += 1
        else:
            i += 1
    return ''.join(out)

def render_write(code):
    """还原 response 里 document.write(...) 最终写出的 HTML"""
    src = unpack(code)
    m = re.search(r'document\.write\(', src)
    if not m:
        return src
    p = m.end() - 1
    e = _pairs(src, p)
    return eval_concat(src[p + 1:e])

def grab(code, pattern):
    txt = render_write(code)
    m = re.search(pattern, txt)
    return m.group(0) if m else None

if __name__ == '__main__':
    for f, pat in (('/tmp/d1.html', r'/melon/melon-detail-play\?[^"\'<>\s]+'),
                   ('/tmp/play1.txt', r'/media/m3u8\?[^"\'<>\s]+'),
                   ('/tmp/avplay.txt', r'/media/m3u8\?[^"\'<>\s]+')):
        h = open(f, encoding='utf-8', errors='ignore').read()
        print(f, '=>', (grab(h, pat) or 'NONE')[:130])
