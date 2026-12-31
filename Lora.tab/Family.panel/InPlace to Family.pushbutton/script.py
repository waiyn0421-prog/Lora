# -*- coding: utf-8 -*-
"""Lora In-Place Family Studio V2.0."""
__title__ = "In-Place\nFamily Studio"
__author__ = "Lora"
import os
import sys
from pyrevit import forms, script
_lib = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'lib'))
if _lib not in sys.path:
    sys.path.insert(0, _lib)
try:
    from LoraInPlaceStudio import run
    run(os.path.join(os.path.dirname(__file__), 'InPlaceFamilyStudio.xaml'))
except SystemExit:
    raise
except Exception as exc:
    script.get_logger().exception("Lora In-Place Family Studio failed")
    forms.alert("In-Place Family Studio stopped.\n{}\nReview the pyRevit log and Revit Undo state if edits were attempted.".format(exc),
                title="Lora | In-Place Family Studio")
