package app.moa.mobile;

import android.content.Context;
import android.media.MediaRecorder;
import android.os.Build;
import java.io.File;
import java.util.UUID;

/** 앱이 맡는 녹음. 화면이 꺼지거나 다른 앱으로 가도 RecService 가 붙잡아 계속 녹음한다. */
final class Rec {
    private static MediaRecorder mr;
    private static String id;
    private static long t0;

    static File dir(Context c) { File d = new File(c.getFilesDir(), "rec"); d.mkdirs(); return d; }

    static synchronized boolean on() { return mr != null; }
    static synchronized long startedAt() { return t0; }

    static synchronized String start(Context c) {
        if (mr != null) return "ok";
        id = UUID.randomUUID().toString();
        File f = new File(dir(c), id + ".m4a");
        MediaRecorder m = Build.VERSION.SDK_INT >= 31 ? new MediaRecorder(c) : new MediaRecorder();
        try {
            m.setAudioSource(MediaRecorder.AudioSource.MIC);
            m.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
            m.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
            m.setAudioChannels(1);
            m.setAudioSamplingRate(44100);
            m.setAudioEncodingBitRate(96000);
            m.setOutputFile(f.getAbsolutePath());
            m.prepare();
            m.start();
        } catch (Exception e) {
            m.release();
            f.delete();
            return "error";
        }
        mr = m;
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
        try { mr.stop(); } catch (Exception e) { /* 너무 짧으면 실패할 수 있다 */ }
        mr.release();
        mr = null;
        return "{\"id\":\"" + id + "\",\"secs\":" + secs + "}";
    }
}
