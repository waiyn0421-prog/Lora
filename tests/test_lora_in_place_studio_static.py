# -*- coding: utf-8 -*-
"""Static wiring checks only; Revit/WPF runtime required for host validation."""
import ast
import os
import re
import unittest
import xml.etree.ElementTree as ET
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),'..'))
BUNDLE=os.path.join(ROOT,'Lora.tab','Family.panel','InPlace to Family.pushbutton')
def read(path):
    with open(path,'r',encoding='utf-8') as f: return f.read()

class StaticTests(unittest.TestCase):
    def test_xaml_wiring(self):
        xml=ET.parse(os.path.join(BUNDLE,'InPlaceFamilyStudio.xaml'))
        names={e.attrib['{http://schemas.microsoft.com/winfx/2006/xaml}Name'] for e in xml.iter()
               if '{http://schemas.microsoft.com/winfx/2006/xaml}Name' in e.attrib}
        source=read(os.path.join(ROOT,'lib','LoraInPlaceStudio.py'))
        refs=set(re.search(r"CONTROLS='([^']+)'",source).group(1).split())
        self.assertTrue(refs.issubset(names))
        self.assertTrue(set(re.findall(r"self\.c\['([^']+)'\]",source)).issubset(refs))
        self.assertTrue(set(re.findall(r"\bc\['([^']+)'\]",source)).issubset(refs))

    def test_syntax(self):
        for path in [os.path.join(ROOT,'lib',name) for name in ('LoraInPlaceNaming.py','LoraInPlaceConversion.py','LoraInPlaceStudio.py')]+[os.path.join(BUNDLE,'script.py')]:
            ast.parse(read(path))

    def test_icon(self):
        with open(os.path.join(BUNDLE,'icon.png'),'rb') as f:
            self.assertEqual(f.read(8),b'\x89PNG\r\n\x1a\n')

if __name__=='__main__': unittest.main()
