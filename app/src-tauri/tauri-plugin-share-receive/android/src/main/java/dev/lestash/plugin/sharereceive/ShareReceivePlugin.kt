package dev.lestash.plugin.sharereceive

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import android.webkit.MimeTypeMap
import android.webkit.WebView
import app.tauri.annotation.Command
import app.tauri.annotation.TauriPlugin
import app.tauri.plugin.Invoke
import app.tauri.plugin.JSArray
import app.tauri.plugin.JSObject
import app.tauri.plugin.Plugin
import java.io.File
import java.util.UUID
import java.util.concurrent.atomic.AtomicReference

/**
 * Receives what other apps share to LeStash (#462).
 *
 * Each shared file is copied at once into the app's own `shares` folder, because
 * the sender's read grant lasts only as long as this activity. The copy is named
 * by a fresh id, never by the sender's file name: that name is untrusted, and is
 * kept only as a label. The page takes the share with `get_share` and reads each
 * file by id with `read_share`; Rust builds the path from the id.
 */
@TauriPlugin
class ShareReceivePlugin(private val activity: Activity) : Plugin(activity) {

    companion object {
        /** Suffixes the server imports as text (lestash.core.text_files.FORMATS). */
        private val TEXT_SUFFIXES = listOf(".txt", ".md", ".markdown")

        /** Stream types imported as text; text/html and others have their own routes. */
        private val TEXT_TYPES = setOf("text/plain", "text/markdown", "text/x-markdown")

        /** Copies the page never took are removed after a day. */
        private const val KEEP_MS = 24L * 60 * 60 * 1000
    }

    /**
     * The share waiting for the page. Shares arrive on the main thread and are taken on
     * a command thread, so the hand-over is one atomic swap: none is lost or taken twice.
     */
    private val pending = AtomicReference<JSObject?>(null)

    private val dir: File
        get() = File(activity.cacheDir, "shares").apply { mkdirs() }

    override fun load(webView: WebView) {
        super.load(webView)
        // A share that started the app. Android hands the same intent back when the
        // app is reopened from Recents, after it was handled, so that one is skipped.
        // Rotation and theme changes don't recreate the activity (configChanges in
        // the manifest), so they never hand it back.
        val intent = activity.intent
        if (intent != null && (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) == 0) {
            receive(intent)
        }
    }

    override fun onNewIntent(intent: Intent) {
        receive(intent)  // a share while the app was running
    }

    @Command
    fun takeShare(invoke: Invoke) {
        val out = JSObject()
        out.put("dir", dir.absolutePath)
        pending.getAndSet(null)?.let { out.put("share", it) }
        invoke.resolve(out)
    }

    private fun receive(intent: Intent?) {
        val share = intent?.let { read(it) } ?: return
        pending.set(share)
        // Handled: the same intent must not import twice if the plugin loads again.
        activity.intent = Intent(Intent.ACTION_MAIN)
    }

    private fun read(intent: Intent): JSObject? {
        val action = intent.action ?: return null
        if (action != Intent.ACTION_SEND && action != Intent.ACTION_SEND_MULTIPLE) return null
        val mimeType = intent.type ?: return null
        removeOld()
        val share = JSObject()
        share.put("mimeType", mimeType)
        val files = JSArray()

        if (action == Intent.ACTION_SEND_MULTIPLE && mimeType.startsWith("image/")) {
            val uris = intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM)
                ?.filter { isForeignContent(it) } ?: return null
            for (uri in uris) {
                val name = nameOf(uri)
                copy(uri, typeOf(uri, mimeType, name), name ?: "shared_image.jpg")?.let { files.put(it) }
            }
            if (files.length() == 0) return null  // none could be read: keep any share still waiting
        } else if (mimeType.startsWith("audio/") || mimeType.startsWith("image/")) {
            val uri = sharedStream(intent) ?: return null
            val fallback = if (mimeType.startsWith("audio/")) "shared_audio.m4a" else "shared_image.jpg"
            val name = nameOf(uri)
            files.put(copy(uri, typeOf(uri, mimeType, name), name ?: fallback) ?: return null)
        } else if (mimeType == "application/pdf") {
            val uri = sharedStream(intent) ?: return null
            files.put(copy(uri, "application/pdf", nameOf(uri) ?: "shared.pdf") ?: return null)
        } else if (mimeType == "text/html" || mimeType == "application/xhtml+xml") {
            // An HTML file, or else the page's text
            val uri = sharedStream(intent)
            if (uri != null) {
                share.put("mimeType", "text/html")
                files.put(copy(uri, "text/html", nameOf(uri) ?: "shared_page.html") ?: return null)
            } else if (!putText(intent, share)) {
                return null
            }
        } else if (mimeType.startsWith("text/")) {
            // A text or Markdown file comes as a stream; a selection or link as text (#389).
            // A stream that isn't text, such as a link's preview image, leaves the text alone.
            val uri = sharedStream(intent)
            val hasText = intent.getStringExtra(Intent.EXTRA_TEXT) != null
            val file = if (uri != null && isTextFile(uri, hasText)) textFile(uri, mimeType) else null
            if (file != null) {
                share.put("mimeType", file.getString("mimeType"))
                files.put(file)
            } else if (!putText(intent, share)) {
                return null
            }
        } else {
            // A generic type, such as application/octet-stream: go by the file's suffix
            val uri = sharedStream(intent) ?: return null
            val name = nameOf(uri) ?: ""
            val file = when {
                name.endsWith(".html", true) || name.endsWith(".htm", true) -> copy(uri, "text/html", name)
                name.endsWith(".pdf", true) -> copy(uri, "application/pdf", name)
                TEXT_SUFFIXES.any { name.endsWith(it, true) } -> textFile(uri, mimeType)
                else -> null
            } ?: return null
            share.put("mimeType", file.getString("mimeType"))
            files.put(file)
        }

        share.put("files", files)
        return share
    }

    /** The share's text and subject, when no file came with it. */
    private fun putText(intent: Intent, share: JSObject): Boolean {
        val text = intent.getStringExtra(Intent.EXTRA_TEXT) ?: return false
        share.put("text", text)
        intent.getStringExtra(Intent.EXTRA_SUBJECT)?.let { share.put("subject", it) }
        return true
    }

    /**
     * Copy a stream into the shares folder under a fresh id. The sender's [name]
     * is only a label. Returns null if the stream can't be read.
     */
    private fun copy(uri: Uri, mimeType: String, name: String): JSObject? {
        val id = UUID.randomUUID().toString().replace("-", "")
        val file = File(dir, id)
        try {
            activity.contentResolver.openInputStream(uri)?.use { input ->
                file.outputStream().use { output -> input.copyTo(output) }
            } ?: return null
        } catch (e: Exception) {
            file.delete()  // a half-copied file would stay in the folder
            return null
        }
        return JSObject().apply {
            put("id", id)
            put("name", name)
            put("mimeType", mimeType)
        }
    }

    /**
     * Copy a shared text or Markdown file. Its label keeps a suffix the server
     * imports (.txt, .md, .markdown), so a file named without one still imports.
     */
    private fun textFile(uri: Uri, mimeType: String): JSObject? {
        var name = nameOf(uri) ?: "shared"
        if (TEXT_SUFFIXES.none { name.endsWith(it, true) }) {
            name += if (mimeType.contains("markdown")) ".md" else ".txt"
        }
        val markdown = !name.endsWith(".txt", true)
        return copy(uri, if (markdown) "text/markdown" else "text/plain", name)
    }

    /** Remove copies the page never took. */
    private fun removeOld() {
        val cutoff = System.currentTimeMillis() - KEEP_MS
        dir.listFiles()?.filter { it.lastModified() < cutoff }?.forEach { it.delete() }
    }

    /** The share's file, if another app's content provider holds it (see [isForeignContent]). */
    private fun sharedStream(intent: Intent): Uri? =
        intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM)?.takeIf { isForeignContent(it) }

    /**
     * Only content:// addresses from another app's provider are read. A file:// address,
     * or one of LeStash's own provider, would let another app make LeStash read and
     * import LeStash's private files.
     */
    private fun isForeignContent(uri: Uri): Boolean =
        uri.scheme == "content" && uri.authority != "${activity.packageName}.fileprovider"

    /**
     * True if the stream is a text or Markdown file: by its name's suffix, or by
     * its own type. A stream of unknown or generic type counts when the share
     * carries no text, since then the stream is all that was shared.
     */
    private fun isTextFile(uri: Uri, hasText: Boolean): Boolean {
        val name = nameOf(uri) ?: ""
        if (TEXT_SUFFIXES.any { name.endsWith(it, true) }) return true
        val base = streamType(uri)
        if (base == null || base == "application/octet-stream") return !hasText
        return base in TEXT_TYPES
    }

    /**
     * A concrete type for a shared audio or image file, of the share's own family:
     * the stream's type, else one from the name's suffix, else the share's, else a
     * default. Never a wildcard type, or application/octet-stream.
     */
    private fun typeOf(uri: Uri, shared: String, name: String?): String {
        val family = shared.substringBefore('/') + "/"
        fun concrete(type: String?) = type?.takeIf { it.startsWith(family) && '*' !in it }
        val bySuffix = name?.substringAfterLast('.', "")?.lowercase()
            ?.let { MimeTypeMap.getSingleton().getMimeTypeFromExtension(it) }
        return concrete(streamType(uri)) ?: concrete(bySuffix) ?: concrete(shared)
            ?: if (family == "audio/") "audio/mp4" else "image/jpeg"
    }

    private fun streamType(uri: Uri): String? =
        try { activity.contentResolver.getType(uri) } catch (e: Exception) { null }
            ?.substringBefore(';')?.trim()?.lowercase()

    /** The sender's name for the file: a label only, never part of a path. */
    private fun nameOf(uri: Uri): String? {
        // A provider that refuses the query mustn't crash the share
        try {
            activity.contentResolver.query(uri, null, null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if (idx >= 0) return cursor.getString(idx)
                }
            }
        } catch (e: Exception) {
            // fall back to the address's last segment
        }
        return uri.lastPathSegment
    }
}
