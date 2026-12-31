
import sys

try:
    import bst_core as nativo
except ModuleNotFoundError as error:
    if error.name != "bst_core" or getattr(sys, "frozen", False):
        raise
    nativo = None
else:
    if getattr(nativo, "VERSION_API", None) != 1:
        raise ImportError("La versión de bst_core no es compatible con BetterStock.")
