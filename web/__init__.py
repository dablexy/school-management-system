# -*- coding: utf-8 -*-
"""web/__init__.py —— 让 web 成为一个包，并暴露 create_app"""

from web.app import create_app

__all__ = ['create_app']
