package app.moa.mobile;

import android.content.Context;
import android.media.MediaRecorder;
import android.os.Build;
import java.io.File;
import java.util.UUID;
import org.json.JSONArray;
import org.json.JSONObject;

/** 앱이 맡는 녹음. 화면이 꺼지거나 다른 앱으로 가도 RecService 가 붙잡아 계속 녹음한다.
 *  AAC(ADTS) 로 쓴다: 앱이 갑자기 꺼져도 그때까지 녹음한 것이 온전히 남고, 화면이 조금씩 나눠 풀 수 있다. */
final class Rec {
    private static MediaRecorder mr;
    private static String id;
    private static long t0;

    static File dir(Context c) { File d = new File(c.getFilesDir(), "rec"); d.mkdirs(); return d; }

    /** 녹음 번호로 파일을 찾는다(예전 판은 .m4a, 지금은 .aac). 없으면 null. */
    static File file(Context c, String id) {
        if (id == null || !id.matches("[\\w-]{8,64}")) return null;
        for (String ext : new String[]{".aac", ".m4a"}) {
            File f = new File(dir(c), id + ext);
            if (f.isFile()) return f;
        }
        return null;
    }

    static synchronized boolean on() { return mr != null; }
    static synchronized long startedAt() { return t0; }
    static synchronized String current() { return mr == null ? null : id; }

    static synchronized String start(Context c) {
        if (mr != null) return "ok";
        String nid = UUID.randomUUID().toString();
        File f = new File(dir(c), nid + ".aac");
        MediaRecorder m = Build.VERSION.SDK_INT >= 31 ? new MediaRecorder(c) : new MediaRecorder();
        try {
            m.setAudioSource(MediaRecorder.AudioSource.MIC);
            m.setOutputFormat(MediaRecorder.OutputFormat.AAC_ADTS);
            m.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
            m.setAudioChannels(1);
            m.setAudioSamplingRate(32000);
            m.setAudioEncodingBitRate(64000);       // 한 시간에 약 29MB
            m.setOutputFile(f.getAbsolutePath());
            m.prepare();
            m.start();
        } catch (Exception e) {
            m.release();
            f.delete();
            return "error";
        }
        mr = m;
        id = nid;
        t0 = System.currentTimeMillis();
        return "ok";
    }

    static synchronized int level() {
        try { return mr == null ? 0 : mr.getMaxAmplitude(); } catch (Exception e) { return 0; }
    }

    /** 멈추고 {"id":..., "secs":...} 를 돌려준다. */
    static synchronized String stop() {
        if (mr == null) return "{}";
        double secs = (System.currentTimeMillis() - t0) / 1000.0;
        try { mr.stop(); } catch (Exception e) { /* 너무 짧으면 실패할 수 있다. ADTS 는 그래도 쓴 만큼 남는다 */ }
        mr.release();
        mr = null;
        return "{\"id\":\"" + id + "\",\"secs\":" + secs + "}";
    }

    /** 화면이 아직 메모로 만들지 않은 녹음(앱이 녹음 중에 꺼졌을 때 등). 지금 녹음 중인 것은 뺀다. */
    static synchronized String leftovers(Context c) {
        JSONArray a = new JSONArray();
        File[] fs = dir(c).listFiles();
        if (fs != null) for (File f : fs) {
            String n = f.getName();
            int dot = n.lastIndexOf('.');
            if (dot < 0 || f.length() < 1024) continue;
            String fid = n.substring(0, dot);
            if (mr != null && fid.equals(id)) continue;
            try { a.put(new JSONObject().put("id", fid).put("size", f.length()).put("mtime", f.lastModified())); } catch (Exception e) { /* 건너뜀 */ }
        }
        return a.toString();
    }
}
