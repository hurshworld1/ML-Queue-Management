from fastapi import APIRouter, Depends, HTTPException

from backend import runtime
from backend.security import require_admin
from backend.schemas.queue import PredictionRequest, PredictionResult

router = APIRouter(prefix="/api", tags=["Prediction model"])


@router.get("/model/metrics")
def metrics():
    out = runtime.active().predictor.get_metrics()
    out["simulated"] = runtime.simulation.running
    try:
        from ml.train import load_latest_metadata
        out["batch_model"] = load_latest_metadata()
    except Exception:
        out["batch_model"] = None
    return out


@router.get("/model/predictor", include_in_schema=False)
def predictor():
    return runtime.active().predictor.get_metrics()


@router.get("/model/outcomes")
def outcomes(limit: int = 80):
    """What was predicted against what happened, newest last."""
    items = [o for o in runtime.active().outcomes if o["people_ahead"] > 0]
    return items[-max(1, min(400, limit)):]


@router.post("/predict", response_model=PredictionResult, dependencies=[Depends(require_admin)])
def predict(request: PredictionRequest):
    """Predict with the trained (offline) model."""
    try:
        from ml.train import load_latest_model, predict_wait
        model, scaler, metadata = load_latest_model()
    except FileNotFoundError:
        raise HTTPException(404, "No trained model yet. Run: python run.py train")
    except Exception as error:
        raise HTTPException(500, f"The saved model could not be loaded. Run: python run.py train ({error})")
    result = predict_wait(model, scaler, request.features.model_dump())
    result["model_version"] = metadata.get("version", "unknown")
    return PredictionResult(**result)
