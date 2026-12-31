# -*- coding: utf-8 -*-
"""Offline tests for naming only; does not import Revit."""
import os
import sys
import unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'lib')))
import LoraInPlaceNaming as n

class NamingTests(unittest.TestCase):
    def setUp(self):
        self.iso={'Project':'AUTO','Originator':'HIVE','Volume':'XX','Level':'01','Type':'RF','Role':'AUTO'}
        self.ctx={'Project':'P001','Role':'A','Original Family':'Facade Fin','Category':'Generic Models'}

    def test_iso(self):
        self.assertEqual(n.iso_name(self.iso,self.ctx,1,4),'P001-HIVE-XX-01-RF-A-0001')

    def test_auto_missing(self):
        with self.assertRaises(ValueError): n.iso_name(self.iso,{},1,4)

    def test_invalid_iso_token(self):
        self.iso['Originator']='HIVE-01'
        with self.assertRaises(ValueError): n.iso_name(self.iso,self.ctx,1,4)

    def test_iso_width(self):
        with self.assertRaises(ValueError): n.iso_name(self.iso,self.ctx,100,2)

    def test_custom_fields(self):
        fields=[['D','Text','ARC'],['Component','Original Family',''],['No','Sequence','']]
        self.assertEqual(n.custom_name(fields,'_',self.ctx,12,3),'ARC_Facade_Fin_012')

    def test_custom_parameter_resolution(self):
        fields=[['Class','Element Parameter','IFC Code'],['SEQ','Sequence','']]
        self.assertEqual(n.custom_name(fields,'-',{},7,4,True,lambda source,value:'A 100'),'A_100-0007')

    def test_custom_missing(self):
        with self.assertRaises(ValueError): n.custom_name([['Material','Material','']],'_',{},1)

    def test_manual_name_validation(self):
        for name in ['bad/name','CON','COM1.rfa','name.','?','', 'a'*181]:
            with self.assertRaises(ValueError): n.validate_name(name)
        self.assertEqual(n.validate_name('Facade.rfa'),'Facade')

    def test_case_insensitive_duplicate(self):
        self.assertEqual(n.conflicts(['A','b','a','C',''],['B']),[True,True,True,False,False])

    def test_manual_order_separator(self):
        a=[['A','Text','One'],['B','Text','Two']]
        self.assertEqual(n.custom_name(a[::-1],'-',{},1,3,True),'TWO-ONE')

if __name__=='__main__': unittest.main()
