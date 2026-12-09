# -*- coding: utf-8 -*-
"""解析 Confluence 导出的 MHTML(.doc) 文档，提取表格为文本"""
import email
import quopri
import re
import sys
from bs4 import BeautifulSoup


def extract_html(path):
    with open(path, 'rb') as f:
        raw = f.read()
    msg = email.message_from_bytes(raw)
    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype == 'text/html':
            payload = part.get_payload(decode=True)
            charset = part.get_content_charset() or 'utf-8'
            return payload.decode(charset, errors='replace')
    return None


def html_to_tables(html):
    soup = BeautifulSoup(html, 'lxml')
    out = []
    # 先输出标题
    for h in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5']):
        t = h.get_text(' ', strip=True)
        if t:
            out.append('### ' + t)
    tables = soup.find_all('table')
    for i, tb in enumerate(tables):
        out.append(f'\n--- TABLE {i+1} ---')
        for tr in tb.find_all('tr'):
            cells = [td.get_text(' ', strip=True) for td in tr.find_all(['td', 'th'])]
            out.append(' | '.join(cells))
    if not tables:
        out.append(soup.get_text('\n', strip=True))
    return '\n'.join(out)


if __name__ == '__main__':
    for p in sys.argv[1:]:
        print('=' * 100)
        print('FILE:', p)
        print('=' * 100)
        html = extract_html(p)
        if html:
            print(html_to_tables(html))
        else:
            print('NO HTML FOUND')
