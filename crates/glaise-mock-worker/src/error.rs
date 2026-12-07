//! The error answer of every operation: an HTTP status and an `ErrorInfo` body.

use axum::Json;
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use glaise_protocol::common::{ErrorCode, ErrorInfo};

#[derive(Debug)]
pub struct ApiError {
    status: StatusCode,
    info: ErrorInfo,
}

impl ApiError {
    /// 400: the request names something unknown or parameters that do not fit.
    pub fn invalid_params(message: impl Into<String>) -> Self {
        Self {
            status: StatusCode::BAD_REQUEST,
            info: ErrorInfo::new(ErrorCode::InvalidParams, message),
        }
    }

    /// 500: a local operation failed.
    pub fn internal(message: impl Into<String>) -> Self {
        Self {
            status: StatusCode::INTERNAL_SERVER_ERROR,
            info: ErrorInfo::new(ErrorCode::Internal, message),
        }
    }

    /// 403: the request came from a web page, not from the control plane.
    pub fn forbidden(message: impl Into<String>) -> Self {
        Self { status: StatusCode::FORBIDDEN, info: ErrorInfo::new(ErrorCode::Forbidden, message) }
    }

    /// 415: the body is not JSON.
    pub fn not_json(message: impl Into<String>) -> Self {
        Self {
            status: StatusCode::UNSUPPORTED_MEDIA_TYPE,
            info: ErrorInfo::new(ErrorCode::InvalidParams, message),
        }
    }

    /// 409: valid request, wrong moment (the worker is busy).
    pub fn conflict(message: impl Into<String>) -> Self {
        Self { status: StatusCode::CONFLICT, info: ErrorInfo::new(ErrorCode::Conflict, message) }
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        (self.status, Json(self.info)).into_response()
    }
}
