# -*- coding: utf-8 -*-
"""Lora View Aligner Studio: preview and align explicitly selected viewports."""
__title__ = "Align\nViewports"
__author__ = "Lora"
import os
import sys
from pyrevit import forms, script

_lib = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'lib'))
if _lib not in sys.path:
    sys.path.insert(0, _lib)

try:
    from LoraViewAlignerStudio import run
    run(os.path.join(os.path.dirname(__file__), 'ViewAlignerStudio.xaml'))
except SystemExit:
    raise
except Exception as exc:
    script.get_logger().exception("Lora View Aligner Studio failed")
    forms.alert("View Aligner Studio stopped.\n{}\n\nReview the pyRevit log and Revit Undo state if an edit was attempted.".format(exc),
                title="Lora | View Aligner Studio")
