package za.org.edudashpro.familysafety.api

/** Explicit v1 wire DTOs; no generated entities in this greenfield project. */
data class TokenWire(val accessToken: String, val refreshToken: String, val accessExpiresAt: String)
data class ChildWire(val id: String, val displayName: String, val state: String)
data class PairingWire(val pairingId: String, val pairingSecret: String, val expiresAt: String)
data class ObservationWire(
    val idempotencyKey: String,
    val observationType: String,
    val observedAt: String,
    val elapsedRealtimeMs: Long?,
    val bootId: String?,
    val motionState: String?,
    val payload: String,
)
