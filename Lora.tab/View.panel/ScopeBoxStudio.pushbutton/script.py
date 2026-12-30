# -*- coding: utf-8 -*-
"""Lora | Scope Box Studio. Preview for Revit 2024-2025; live qualification pending."""
import os
import sys
from pyrevit import script

lib = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'lib'))
if lib not in sys.path:
    sys.path.insert(0, lib)

try:
    from LoraScopeBoxStudio import run
    run()
except SystemExit:
    raise
except Exception as exc:
    script.get_logger().exception('Scope Box Studio failed to start')
    from pyrevit import forms
    forms.alert('Scope Box Studio could not start.\n\n{}'.format(exc),
                title='Lora | Scope Box Studio', warn_icon=True)
