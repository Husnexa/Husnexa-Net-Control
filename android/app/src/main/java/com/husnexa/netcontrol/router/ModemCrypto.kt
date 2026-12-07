package com.husnexa.netcontrol.router

import java.util.Base64
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * The modem's web page hides Wi-Fi keys and account passwords with CryptoJS `AES.encrypt(text, passphrase)`:
 * the OpenSSL "Salted__" format (MD5 key derivation, AES-256-CBC) in base64. The passphrase comes from the
 * `acsRandom` value of GET_WEB_INIT_CFG: `acsRandom.substring(6)` without its last 7 characters.
 * The encrypted text is cut into 64-character pieces joined by a literal backslash + "n", exactly as the page does.
 */
object ModemCrypto {
    private val random = SecureRandom()

    fun passphrase(acsRandom: String): String? {
        val tail = acsRandom.drop(6)
        return if (tail.length > 7) tail.dropLast(7) else null
    }

    fun encrypt(plain: String, passphrase: String, salt: ByteArray = ByteArray(8).also { random.nextBytes(it) }): String {
        val (key, iv) = deriveKeyIv(passphrase.toByteArray(Charsets.UTF_8), salt)
        val cipher = Cipher.getInstance("AES/CBC/PKCS5Padding")
        cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
        val body = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
        val packed = "Salted__".toByteArray(Charsets.US_ASCII) + salt + body
        val b64 = Base64.getEncoder().encodeToString(packed)
        return b64.chunked(64).joinToString("\\n") // two characters: backslash, n
    }

    /** Null when the text is not valid for this passphrase (wrong key, empty, not encrypted). */
    fun decrypt(text: String, passphrase: String): String? {
        return try {
            val clean = text.replace("\\n", "").filterNot { it.isWhitespace() }
            val raw = Base64.getDecoder().decode(clean)
            if (raw.size < 32 || String(raw, 0, 8, Charsets.US_ASCII) != "Salted__") return null
            val salt = raw.copyOfRange(8, 16)
            val (key, iv) = deriveKeyIv(passphrase.toByteArray(Charsets.UTF_8), salt)
            val cipher = Cipher.getInstance("AES/CBC/PKCS5Padding")
            cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
            String(cipher.doFinal(raw, 16, raw.size - 16), Charsets.UTF_8)
        } catch (_: Exception) {
            null
        }
    }

    /** OpenSSL EVP_BytesToKey with MD5 and one round: 32 key bytes + 16 IV bytes. */
    private fun deriveKeyIv(pass: ByteArray, salt: ByteArray): Pair<ByteArray, ByteArray> {
        val md5 = MessageDigest.getInstance("MD5")
        var block = ByteArray(0)
        var all = ByteArray(0)
        while (all.size < 48) {
            md5.reset()
            block = md5.digest(block + pass + salt)
            all += block
        }
        return all.copyOfRange(0, 32) to all.copyOfRange(32, 48)
    }
}

