# -*- coding: utf-8 -*-
"""Pure naming and validation helpers for In-Place Family Studio (IronPython 2/3)."""
from __future__ import unicode_literals
import re
import ntpath
try:
    text_type = unicode
except NameError:
    text_type = str

ISO_FIELDS = ('Project', 'Originator', 'Volume', 'Level', 'Type', 'Role', 'Number')
SOURCES = ('Text', 'Project Number', 'Project Name', 'Original Family', 'Category',
           'Level', 'Material', 'Mark', 'Type Mark', 'Element ID', 'Sequence',
           'Element Parameter', 'Type Parameter')
INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = set(['CON','PRN','AUX','NUL'] + ['COM%d' % n for n in range(1,10)]
               + ['LPT%d' % n for n in range(1,10)])

def as_text(value):
    return '' if value is None else text_type(value).strip()

def safe_token(value):
    return re.sub(r'[^\w]+', '_', as_text(value), flags=re.UNICODE).strip('_')

def code(value):
    value = as_text(value).upper()
    if not re.match(r'^[A-Z0-9]+$', value):
        raise ValueError('ISO-style fields require nonempty letters/digits: %s' % value)
    return value

def validate_name(value):
    name = as_text(value)
    if name.lower().endswith('.rfa'):
        name = name[:-4]
    if not name or name in ('.','..') or name.endswith(('.', ' ')) or INVALID.search(name):
        raise ValueError('Invalid RFA family name: %s' % name)
    if name.split('.')[0].upper() in RESERVED or len(name) > 180:
        raise ValueError('Reserved or excessively long family name: %s' % name)
    return name

def iso_name(values, context, sequence, digits=4):
    fields = []
    for key in ISO_FIELDS[:-1]:
        value = as_text(values.get(key, ''))
        if value.upper() == 'AUTO':
            value = context.get(key, '')
        fields.append(code(value))
    if int(sequence) <= 0 or not 1 <= int(digits) <= 9:
        raise ValueError('Sequence must be positive and width 1–9.')
    if len(str(int(sequence))) > int(digits):
        raise ValueError('Sequence exceeds selected digit width.')
    fields.append(str(int(sequence)).zfill(int(digits)))
    return validate_name('-'.join(fields))

def custom_name(fields, separator, context, sequence, digits=3, uppercase=False, resolver=None):
    if separator not in ('-', '_', ' ', ''):
        raise ValueError('Invalid separator.')
    if not fields or int(sequence) <= 0 or not 1 <= int(digits) <= 9:
        raise ValueError('At least one field and a positive sequence with width 1–9 required.')
    parts = []
    for field in fields:
        label, source, value = field
        if not as_text(label) or source not in SOURCES:
            raise ValueError('Each field needs a name and supported source.')
        if source == 'Text':
            item = as_text(value)
        elif source == 'Sequence':
            if len(str(int(sequence))) > int(digits):
                raise ValueError('Sequence exceeds selected digit width.')
            item = str(int(sequence)).zfill(int(digits))
        elif source in ('Element Parameter', 'Type Parameter'):
            item = safe_token(resolver(source, value) if resolver else '')
        else:
            item = safe_token(context.get(source, ''))
        if not item:
            raise ValueError('No value for field: %s' % label)
        parts.append(item)
    name = separator.join(parts)
    return validate_name(name.upper() if uppercase else name)

def conflicts(names, existing):
    """Mark every occurrence of duplicate names, including first in batch."""
    counts = {}
    taken = set(as_text(n).lower() for n in existing)
    for name in names:
        if name:
            key = as_text(name).lower()
            counts[key] = counts.get(key, 0) + 1
    return [bool(n and (as_text(n).lower() in taken or counts[as_text(n).lower()] > 1))
            for n in names]
