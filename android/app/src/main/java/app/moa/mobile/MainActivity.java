package app.moa.mobile;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ServiceWorkerClient;
import android.webkit.ServiceWorkerController;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;
import androidx.core.content.FileProvider;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import org.json.JSONObject;

/** 모아 허브의 모바일 화면을 열고, 웹이 못 하는 일(화면 꺼져도 녹음, 공유, 인쇄, 사진 찍기)을 맡는다. */
public class MainActivity extends Activity {
    private static final String HUB = BuildConfig.HUB_URL;
    private static final String HOST = Uri.parse(HUB).getHost();
    private static final int PICK = 7, PERM = 8;
    private WebView web, printer;
    private ValueCallback<Uri[]> pickCb;
    private File camFile;
    private String pendingJs;
    private boolean loaded;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setUserAgentString(s.getUserAgentString() + " MoaApp/1");
        web.addJavascriptInterface(new Bridge(), "MoaNative");
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) { return nativeFile(r); }
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if (HOST.equals(u.getHost())) return false;
                try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (Exception e) { /* 열 앱 없음 */ }
                return true;
            }
            // 화면(렌더러)이 메모리가 모자라 죽으면 앱째 꺼지지 않고 다시 연다. 녹음은 앱 쪽에서 계속된다.
            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
                if (v == web) runOnUiThread(MainActivity.this::recreate);
                return true;
            }
            @Override public void onPageFinished(WebView v, String url) {
                loaded = true;
                if (pendingJs != null) { v.evaluateJavascript(pendingJs, null); pendingJs = null; }
            }
        });
        // 화면의 서비스 워커를 거친 요청은 위 WebViewClient 에 오지 않는다. 그 길에서도 녹음 파일을 내준다.
        ServiceWorkerController.getInstance().setServiceWorkerClient(new ServiceWorkerClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebResourceRequest r) { return nativeFile(r); }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest r) {
                if (HOST.equals(r.getOrigin().getHost())) r.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
                else r.deny();
            }
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (pickCb != null) pickCb.onReceiveValue(null);
                pickCb = cb;
                Intent pick = p.createIntent();
                if (p.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                Intent chooser = Intent.createChooser(pick, "고르기");
                String[] types = p.getAcceptTypes();
                if (types.length > 0 && types[0].startsWith("image")) {       // 사진은 바로 찍을 수도 있게
                    try {
                        File d = new File(getCacheDir(), "cam"); d.mkdirs();
                        camFile = new File(d, "cam-" + System.currentTimeMillis() + ".jpg");
                        Intent cam = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, FileProvider.getUriForFile(MainActivity.this, "app.moa.mobile.files", camFile))
                                .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{cam});
                    } catch (Exception e) { camFile = null; }
                } else camFile = null;
                try { startActivityForResult(chooser, PICK); } catch (Exception e) { pickCb = null; return false; }
                return true;
            }
        });
        if (Build.VERSION.SDK_INT >= 33) askPerms(Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS);
        else askPerms(Manifest.permission.RECORD_AUDIO);
        boolean rec = "app.moa.mobile.REC".equals(getIntent().getAction());
        web.loadUrl(HUB + "/" + (rec ? "?rec=1" : ""));
        takeShare(getIntent());
    }

    /** /__native/rec/<번호> → 앱이 녹음한(또는 공유로 받은) 파일. */
    private WebResourceResponse nativeFile(WebResourceRequest r) {
        Uri u = r.getUrl();
        if (!HOST.equals(u.getHost()) || u.getPath() == null || !u.getPath().startsWith("/__native/rec/")) return null;
        File f = Rec.file(this, u.getLastPathSegment());
        Map<String, String> h = new HashMap<>();
        h.put("Cache-Control", "no-store");
        h.put("X-Moa-Native", "1");
        try {
            if (f != null) return new WebResourceResponse(f.getName().endsWith(".aac") ? "audio/aac" : "audio/mp4", null, 200, "OK", h, new FileInputStream(f));
        } catch (Exception e) { /* 아래 404 */ }
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", h, new ByteArrayInputStream(new byte[0]));
    }

    @Override protected void onDestroy() {
        if (web != null) { web.removeJavascriptInterface("MoaNative"); web.destroy(); }
        super.onDestroy();
    }

    private void askPerms(String... ps) {
        for (String p : ps) if (checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) { requestPermissions(ps, PERM); return; }
    }

    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        setIntent(i);
        if ("app.moa.mobile.REC".equals(i.getAction())) run("if(window.moaRec)moaRec();else location.href='/?rec=1'");
        takeShare(i);
    }

    private void run(String js) {
        if (loaded) web.evaluateJavascript(js, null); else pendingJs = js;
    }

    /** 공유로 받은 녹음 파일을 앱 안에 옮겨 두고 화면에 알린다. */
    private void takeShare(Intent i) {
        if (!Intent.ACTION_SEND.equals(i.getAction())) return;
        Uri u = i.getParcelableExtra(Intent.EXTRA_STREAM);
        if (u == null) return;
        String name = "공유한 녹음";
        try (Cursor c = getContentResolver().query(u, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) name = c.getString(0);
        } catch (Exception e) { /* 이름 없음 */ }
        String id = UUID.randomUUID().toString();
        final String nm = name;
        i.setAction(Intent.ACTION_MAIN);           // 화면이 다시 그려질 때 또 받지 않게
        new Thread(() -> {                         // 큰 파일도 화면이 멈추지 않게 따로 옮긴다
            File f = new File(Rec.dir(this), id + ".m4a");
            try (InputStream in = getContentResolver().openInputStream(u); OutputStream out = new FileOutputStream(f)) {
                byte[] buf = new byte[65536]; int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            } catch (Exception e) {
                f.delete();
                runOnUiThread(() -> Toast.makeText(this, "녹음 파일을 받지 못했어요.", Toast.LENGTH_SHORT).show());
                return;
            }
            runOnUiThread(() -> run("window.moaShared&&moaShared(" + JSONObject.quote(id) + "," + JSONObject.quote(nm) + ")"));
        }).start();
    }

    @Override protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req != PICK || pickCb == null) return;
        Uri[] got = null;
        if (res == RESULT_OK) {
            if (data != null && data.getClipData() != null) {
                ClipData cd = data.getClipData(); got = new Uri[cd.getItemCount()];
                for (int k = 0; k < got.length; k++) got[k] = cd.getItemAt(k).getUri();
            } else if (data != null && data.getData() != null) got = new Uri[]{data.getData()};
            else if (camFile != null && camFile.length() > 0) got = new Uri[]{FileProvider.getUriForFile(this, "app.moa.mobile.files", camFile)};
        }
        pickCb.onReceiveValue(got);
        pickCb = null;
    }

    @Override public void onBackPressed() {
        web.evaluateJavascript("window.moaBack&&moaBack()", v -> { if (!"true".equals(v)) moveTaskToBack(true); });
    }

    private File outFile(String name) {
        File d = new File(getCacheDir(), "out"); d.mkdirs();
        for (File old : d.listFiles()) if (System.currentTimeMillis() - old.lastModified() > 3_600_000) old.delete();
        return new File(d, name.replaceAll("[\\\\/:*?\"<>|]", " ").trim());
    }

    /** 화면(자바스크립트)이 부르는 것들 */
    final class Bridge {
        @JavascriptInterface public String recStart() {
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                runOnUiThread(() -> requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, PERM));
                return "denied";
            }
            String r = Rec.start(MainActivity.this);
            if ("ok".equals(r)) startForegroundService(new Intent(MainActivity.this, RecService.class));
            return r;
        }
        @JavascriptInterface public int recLevel() { return Rec.level(); }
        @JavascriptInterface public String recStop() {
            String r = Rec.stop();
            stopService(new Intent(MainActivity.this, RecService.class));
            return r;
        }
        @JavascriptInterface public String recState() { return "{\"on\":" + Rec.on() + ",\"t0\":" + Rec.startedAt() + "}"; }
        @JavascriptInterface public void recDone(String id) {
            File f;
            while ((f = Rec.file(MainActivity.this, id)) != null && !id.equals(Rec.current())) if (!f.delete()) break;
        }
        @JavascriptInterface public String recLeft() { return Rec.leftovers(MainActivity.this); }
        @JavascriptInterface public double recSize(String id) { File f = Rec.file(MainActivity.this, id); return f == null ? -1 : f.length(); }
        /** 녹음 파일의 off 바이트부터 len 바이트를 base64 로. 화면이 이것으로 파일을 조금씩 받아 간다(네트워크·서비스 워커를 거치지 않는다). */
        @JavascriptInterface public String recRead(String id, double off, int len) {
            File f = Rec.file(MainActivity.this, id);
            if (f == null || off < 0 || len <= 0) return "";
            len = Math.min(len, 4 << 20);
            try (RandomAccessFile raf = new RandomAccessFile(f, "r")) {
                long o = (long) off;
                if (o >= raf.length()) return "";
                byte[] b = new byte[(int) Math.min(len, raf.length() - o)];
                raf.seek(o);
                raf.readFully(b);
                return Base64.encodeToString(b, Base64.NO_WRAP);
            } catch (Exception e) { return ""; }
        }
        @JavascriptInterface public void copy(String text) {
            runOnUiThread(() -> getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("모아", text)));
        }
        @JavascriptInterface public void shareText(String title, String text) {
            Intent i = new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_SUBJECT, title).putExtra(Intent.EXTRA_TEXT, text);
            runOnUiThread(() -> startActivity(Intent.createChooser(i, "보내기")));
        }
        /** 파일(PDF·글·녹음)을 만들어 보내거나 저장할 곳을 고르게 한다. */
        @JavascriptInterface public void saveFile(String name, String mime, String b64) {
            try {
                File f = outFile(name);
                try (OutputStream o = new FileOutputStream(f)) { o.write(Base64.decode(b64, Base64.DEFAULT)); }
                Uri u = FileProvider.getUriForFile(MainActivity.this, "app.moa.mobile.files", f);
                Intent i = new Intent(Intent.ACTION_SEND).setType(mime).putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                i.setClipData(ClipData.newRawUri(name, u));
                runOnUiThread(() -> startActivity(Intent.createChooser(i, "저장하거나 보낼 곳")));
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "파일을 만들지 못했어요.", Toast.LENGTH_SHORT).show());
            }
        }
        /** 큰 파일(긴 녹음)은 조각으로 받는다: saveBegin → saveChunk 여러 번 → saveEnd */
        private File saving;
        @JavascriptInterface public String saveBegin(String name) {
            saving = outFile(name);
            saving.delete();
            return saving.getName();
        }
        @JavascriptInterface public boolean saveChunk(String key, String b64) {
            if (saving == null || !saving.getName().equals(key)) return false;
            try (OutputStream o = new FileOutputStream(saving, true)) { o.write(Base64.decode(b64, Base64.DEFAULT)); return true; }
            catch (Exception e) { return false; }
        }
        @JavascriptInterface public void saveEnd(String key, String mime) {
            if (saving == null || !saving.getName().equals(key)) return;
            File f = saving; saving = null;
            send(f, mime);
        }
        private void send(File f, String mime) {
            try {
                Uri u = FileProvider.getUriForFile(MainActivity.this, "app.moa.mobile.files", f);
                Intent i = new Intent(Intent.ACTION_SEND).setType(mime).putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                i.setClipData(ClipData.newRawUri(f.getName(), u));
                runOnUiThread(() -> startActivity(Intent.createChooser(i, "저장하거나 보낼 곳")));
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "파일을 만들지 못했어요.", Toast.LENGTH_SHORT).show());
            }
        }
        /** 인쇄 화면을 연다(여기서 'PDF로 저장'을 고를 수 있다). */
        @JavascriptInterface public void print(String html, String title) {
            runOnUiThread(() -> {
                printer = new WebView(MainActivity.this);
                printer.setWebViewClient(new WebViewClient() {
                    @Override public void onPageFinished(WebView v, String url) {
                        PrintManager pm = getSystemService(PrintManager.class);
                        pm.print(title, v.createPrintDocumentAdapter(title), new PrintAttributes.Builder().setMediaSize(PrintAttributes.MediaSize.ISO_A4).build());
                    }
                });
                printer.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
            });
        }
    }
}
