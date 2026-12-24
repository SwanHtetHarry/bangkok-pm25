"""Models predict the change from today's level, so 'no change' is the starting point."""
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from .features import FEATURES


def make(name):
    if name == "ridge":
        return make_pipeline(SimpleImputer(), StandardScaler(), Ridge(alpha=100.0))
    if name == "gbm":
        return HistGradientBoostingRegressor(
            loss="absolute_error", learning_rate=0.05, max_iter=200, max_leaf_nodes=8,
            min_samples_leaf=80, l2_regularization=10.0, random_state=0)
    raise ValueError(f"Unknown model: {name}")


def fit(name, train):
    return make(name).fit(train[FEATURES], train["actual"] - train["today"])


def predict(model, rows):
    return (rows["today"] + model.predict(rows[FEATURES])).clip(lower=0)


def known_by(rows, issue_date):
    """Rows whose outcome had been measured by the end of issue_date."""
    return rows[(rows["target_date"] <= issue_date) & rows["actual"].notna()]
