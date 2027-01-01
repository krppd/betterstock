import bst_core as nativo

if getattr(nativo, "VERSION_API", None) != 1:
    raise ImportError("La versión de bst_core no es compatible con BetterStock.")
