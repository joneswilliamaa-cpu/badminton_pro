"""
Hybrid persistent player identity: automatic identity whenever evidence is strong, one minimal
user question when it is not, and the answer kept as a trusted anchor.

It wraps the existing identity stack (legacy / V4 / V5 / V5.1 / V6-P / persistent); it never
replaces the tracker, ByteTrack, the Kalman recovery or any identity stage, and it changes no
existing threshold. Off by default (config/hybrid_identity.yaml).
"""
