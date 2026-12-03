"""Design-of-Experiments toolkit.

Implements designs, model fitting and optimisation from the published DoE
literature (Box, Hunter & Hunter; Montgomery; Fries & Hunter 1980; Fedorov 1972;
Derringer & Suich 1980; Numerical Recipes). Where the literature leaves a choice
open, the docstrings say "our choice".
"""

from doe.factors import Factor, FactorSet
from doe.terms import Term, expand_model, model_matrix, parse_terms

__all__ = ["Factor", "FactorSet", "Term", "expand_model", "model_matrix", "parse_terms"]
__version__ = "0.1.0"
