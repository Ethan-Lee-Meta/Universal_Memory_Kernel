"""
Capsule Security - Signature and encryption support for capsule export/import.
Provides optional signing and encryption for portable capsules.
"""
import json
import hashlib
import hmac
import os
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
from dataclasses import dataclass
import logging

logger = logging.getLogger("umk.capsule.security")


# ===============================
# Data Types
# ===============================

@dataclass
class SignatureInfo:
    """Signature metadata."""
    algorithm: str
    key_id: str
    signature: str
    signed_at: str


@dataclass
class EncryptionInfo:
    """Encryption metadata."""
    algorithm: str
    key_id: str
    nonce: str
    encrypted_at: str


# ===============================
# Signature Service
# ===============================

class SignatureService:
    """
    Service for signing and verifying capsule manifests.
    Uses HMAC-SHA256 by default, supports extension for asymmetric keys.
    """
    
    def __init__(self, secret_key: Optional[str] = None):
        """
        Initialize signature service.
        
        Args:
            secret_key: Secret key for HMAC signing. If None, uses env var UMK_SIGN_KEY
        """
        self.secret_key = secret_key or os.environ.get("UMK_SIGN_KEY", "")
        self.key_id = self._derive_key_id()
    
    def _derive_key_id(self) -> str:
        """Derive key ID from secret."""
        if not self.secret_key:
            return "none"
        return hashlib.sha256(self.secret_key.encode()).hexdigest()[:8]
    
    def sign_manifest(self, manifest: Dict[str, Any]) -> SignatureInfo:
        """
        Sign a capsule manifest.
        
        Args:
            manifest: The manifest dict to sign
        
        Returns:
            SignatureInfo with signature and metadata
        """
        if not self.secret_key:
            raise ValueError("No signing key configured")
        
        # Canonical JSON serialization
        canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False)
        
        # HMAC-SHA256 signature
        signature = hmac.new(
            self.secret_key.encode(),
            canonical.encode(),
            hashlib.sha256
        ).hexdigest()
        
        from datetime import datetime
        return SignatureInfo(
            algorithm="hmac-sha256",
            key_id=self.key_id,
            signature=signature,
            signed_at=datetime.utcnow().isoformat() + "Z"
        )
    
    def verify_signature(self, manifest: Dict[str, Any], 
                         signature_info: SignatureInfo) -> Tuple[bool, str]:
        """
        Verify a capsule manifest signature.
        
        Args:
            manifest: The manifest dict to verify
            signature_info: The signature to check
        
        Returns:
            (is_valid, message)
        """
        if not self.secret_key:
            return False, "No verification key configured"
        
        if signature_info.algorithm != "hmac-sha256":
            return False, f"Unsupported algorithm: {signature_info.algorithm}"
        
        # Recompute signature
        canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False)
        expected = hmac.new(
            self.secret_key.encode(),
            canonical.encode(),
            hashlib.sha256
        ).hexdigest()
        
        if hmac.compare_digest(expected, signature_info.signature):
            return True, "Signature valid"
        else:
            return False, "Signature mismatch"
    
    def is_configured(self) -> bool:
        """Check if signing is configured."""
        return bool(self.secret_key)


# ===============================
# Encryption Service
# ===============================

class EncryptionService:
    """
    Service for encrypting and decrypting capsule content.
    Uses AES-256-GCM by default via Fernet or cryptography library.
    Falls back to XOR obfuscation if cryptography is not available.
    """
    
    def __init__(self, encryption_key: Optional[str] = None):
        """
        Initialize encryption service.
        
        Args:
            encryption_key: Encryption key. If None, uses env var UMK_ENCRYPT_KEY
        """
        self.encryption_key = encryption_key or os.environ.get("UMK_ENCRYPT_KEY", "")
        self._crypto_available = self._check_crypto()
        self.key_id = self._derive_key_id()
    
    def _derive_key_id(self) -> str:
        """Derive key ID from encryption key."""
        if not self.encryption_key:
            return "none"
        return hashlib.sha256(self.encryption_key.encode()).hexdigest()[:8]
    
    def _check_crypto(self) -> bool:
        """Check if cryptography library is available."""
        try:
            from cryptography.fernet import Fernet
            return True
        except ImportError:
            logger.warning("cryptography library not available, using basic obfuscation")
            return False
    
    def _derive_key(self) -> bytes:
        """Derive 32-byte key from password."""
        return hashlib.sha256(self.encryption_key.encode()).digest()
    
    def encrypt_data(self, data: bytes) -> Tuple[bytes, EncryptionInfo]:
        """
        Encrypt data.
        
        Args:
            data: Raw bytes to encrypt
        
        Returns:
            (encrypted_bytes, encryption_info)
        """
        if not self.encryption_key:
            raise ValueError("No encryption key configured")
        
        from datetime import datetime
        nonce = os.urandom(16).hex()
        
        if self._crypto_available:
            encrypted = self._encrypt_aes(data, nonce)
            algorithm = "aes-256-gcm"
        else:
            encrypted = self._obfuscate(data, nonce)
            algorithm = "xor-obfuscate"
        
        info = EncryptionInfo(
            algorithm=algorithm,
            key_id=self.key_id,
            nonce=nonce,
            encrypted_at=datetime.utcnow().isoformat() + "Z"
        )
        
        return encrypted, info
    
    def decrypt_data(self, encrypted: bytes, info: EncryptionInfo) -> bytes:
        """
        Decrypt data.
        
        Args:
            encrypted: Encrypted bytes
            info: Encryption metadata
        
        Returns:
            Decrypted bytes
        """
        if not self.encryption_key:
            raise ValueError("No decryption key configured")
        
        if info.algorithm == "aes-256-gcm":
            if not self._crypto_available:
                raise ValueError("cryptography library required for AES decryption")
            return self._decrypt_aes(encrypted, info.nonce)
        elif info.algorithm == "xor-obfuscate":
            return self._deobfuscate(encrypted, info.nonce)
        else:
            raise ValueError(f"Unsupported algorithm: {info.algorithm}")
    
    def _encrypt_aes(self, data: bytes, nonce: str) -> bytes:
        """Encrypt using AES-256-GCM."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        
        key = self._derive_key()
        nonce_bytes = bytes.fromhex(nonce)[:12]  # GCM uses 12-byte nonce
        
        aesgcm = AESGCM(key)
        return aesgcm.encrypt(nonce_bytes, data, None)
    
    def _decrypt_aes(self, encrypted: bytes, nonce: str) -> bytes:
        """Decrypt AES-256-GCM."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        
        key = self._derive_key()
        nonce_bytes = bytes.fromhex(nonce)[:12]
        
        aesgcm = AESGCM(key)
        return aesgcm.decrypt(nonce_bytes, encrypted, None)
    
    def _obfuscate(self, data: bytes, nonce: str) -> bytes:
        """Simple XOR obfuscation (NOT secure, just prevents casual viewing)."""
        key = self._derive_key()
        nonce_bytes = bytes.fromhex(nonce)
        
        # Combine key and nonce
        full_key = hashlib.sha256(key + nonce_bytes).digest()
        
        result = bytearray()
        for i, b in enumerate(data):
            result.append(b ^ full_key[i % 32])
        
        return bytes(result)
    
    def _deobfuscate(self, data: bytes, nonce: str) -> bytes:
        """Reverse XOR obfuscation."""
        return self._obfuscate(data, nonce)  # XOR is symmetric
    
    def is_configured(self) -> bool:
        """Check if encryption is configured."""
        return bool(self.encryption_key)


# ===============================
# Capsule Security Manager
# ===============================

class CapsuleSecurityManager:
    """
    Manager for capsule security operations.
    Combines signing and encryption.
    """
    
    def __init__(self, sign_key: Optional[str] = None, 
                 encrypt_key: Optional[str] = None):
        self.signer = SignatureService(sign_key) if sign_key else None
        self.encryptor = EncryptionService(encrypt_key) if encrypt_key else None
    
    def secure_export(self, manifest: Dict, content: bytes,
                      sign: bool = False, encrypt: bool = False) -> Dict[str, Any]:
        """
        Apply security to capsule export.
        
        Returns:
            {manifest, content, signature_info, encryption_info}
        """
        result = {
            "manifest": manifest,
            "content": content,
            "signature_info": None,
            "encryption_info": None,
        }
        
        if sign and self.signer and self.signer.is_configured():
            sig = self.signer.sign_manifest(manifest)
            result["signature_info"] = {
                "algorithm": sig.algorithm,
                "key_id": sig.key_id,
                "signature": sig.signature,
                "signed_at": sig.signed_at,
            }
            manifest["signature"] = result["signature_info"]
        
        if encrypt and self.encryptor and self.encryptor.is_configured():
            encrypted, info = self.encryptor.encrypt_data(content)
            result["content"] = encrypted
            result["encryption_info"] = {
                "algorithm": info.algorithm,
                "key_id": info.key_id,
                "nonce": info.nonce,
                "encrypted_at": info.encrypted_at,
            }
            manifest["encryption"] = result["encryption_info"]
        
        return result
    
    def verify_import(self, manifest: Dict, content: bytes) -> Tuple[bytes, Dict]:
        """
        Verify and decrypt capsule import.
        
        Returns:
            (decrypted_content, verification_result)
        """
        result = {
            "signature_valid": None,
            "signature_message": None,
            "decrypted": False,
        }
        
        # Verify signature if present
        if "signature" in manifest and self.signer:
            sig_data = manifest["signature"]
            sig_info = SignatureInfo(
                algorithm=sig_data.get("algorithm", ""),
                key_id=sig_data.get("key_id", ""),
                signature=sig_data.get("signature", ""),
                signed_at=sig_data.get("signed_at", "")
            )
            
            # Remove signature from manifest for verification
            manifest_copy = {k: v for k, v in manifest.items() if k != "signature"}
            valid, msg = self.signer.verify_signature(manifest_copy, sig_info)
            result["signature_valid"] = valid
            result["signature_message"] = msg
        
        # Decrypt if encrypted
        decrypted_content = content
        if "encryption" in manifest and self.encryptor:
            enc_data = manifest["encryption"]
            enc_info = EncryptionInfo(
                algorithm=enc_data.get("algorithm", ""),
                key_id=enc_data.get("key_id", ""),
                nonce=enc_data.get("nonce", ""),
                encrypted_at=enc_data.get("encrypted_at", "")
            )
            
            decrypted_content = self.encryptor.decrypt_data(content, enc_info)
            result["decrypted"] = True
        
        return decrypted_content, result
    
    def get_capabilities(self) -> Dict[str, bool]:
        """Get security capabilities."""
        return {
            "signing_available": self.signer is not None and self.signer.is_configured(),
            "encryption_available": self.encryptor is not None and self.encryptor.is_configured(),
        }


# Factory function
def create_security_manager() -> CapsuleSecurityManager:
    """Create a security manager using environment configuration."""
    sign_key = os.environ.get("UMK_SIGN_KEY")
    encrypt_key = os.environ.get("UMK_ENCRYPT_KEY")
    return CapsuleSecurityManager(sign_key, encrypt_key)
