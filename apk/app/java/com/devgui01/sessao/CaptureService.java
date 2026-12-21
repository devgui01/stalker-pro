package com.devgui01.sessao;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.SystemClock;
import android.util.DisplayMetrics;
import android.view.WindowManager;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.FileWriter;
import java.nio.ByteBuffer;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * Serviço de captura com MediaProjection — o mecanismo oficial do Android.
 *
 * Regras do sistema que este serviço respeita (e que o screencap do Termux não
 * tem como respeitar):
 *  - precisa do consentimento do usuário (o diálogo do MediaProjection);
 *  - roda em primeiro plano com tipo mediaProjection;
 *  - mantém notificação visível na barra enquanto captura.
 *
 * Nada é enviado para fora: os arquivos ficam em
 * Android/data/com.devgui01.sessao/files/sessoes/sessao_<data>/.
 */
public class CaptureService extends Service {

    public static final String CANAL_ID = "sessao";
    public static final int NOTIF_ID = 42;

    public static final String EXTRA_RESULTADO = "resultado";
    public static final String EXTRA_DADOS = "dados";
    public static final String EXTRA_INTERVALO = "intervalo";
    private static final String ACAO_PARAR = "com.devgui01.sessao.PARAR";
    private static final String PREFS = "sessao_prefs";
    private static final String CHAVE_ULTIMA = "ultima_pasta";

    private MediaProjection projecao;
    private VirtualDisplay display;
    private ImageReader leitor;
    private HandlerThread thread;
    private Handler handler;

    private int largura;
    private int altura;
    private int densidade;
    private long intervaloMs = 30_000L;
    private long ultimoSalvo = 0L;
    private int ciclo = 0;
    private File pastaSessao;
    private String modelo;
    private int sdkInt;

    // ------------------------------------------------------------------ helpers
    public static File pastaBase(Context contexto) {
        File externo = contexto.getExternalFilesDir(null);
        if (externo == null) {
            externo = contexto.getFilesDir();
        }
        return new File(externo, "sessoes");
    }

    public static String ultimaPasta(Context contexto) {
        return contexto.getSharedPreferences(PREFS, MODE_PRIVATE)
                .getString(CHAVE_ULTIMA, pastaBase(contexto).getAbsolutePath());
    }

    private static String carimbo() {
        return new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(new Date());
    }

    // ------------------------------------------------------------------- ciclo
    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACAO_PARAR.equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }

        criarCanal();

        int resultado = intent != null ? intent.getIntExtra(EXTRA_RESULTADO, 0) : 0;
        Intent dados = intent != null ? intent.getParcelableExtra(EXTRA_DADOS) : null;
        if (intent != null) {
            intervaloMs = Math.max(5, intent.getIntExtra(EXTRA_INTERVALO, 30)) * 1000L;
        }

        // 1) primeiro plano (obrigatório antes de usar a projeção no Android 14)
        notificacaoInicial();
        if (resultado == 0 || dados == null) {
            stopSelf();
            return START_NOT_STICKY;
        }

        // 2) projeção + callback (o Android 14 exige o callback registrado)
        MediaProjectionManager gerenciador =
                (MediaProjectionManager) getSystemService(MEDIA_PROJECTION_SERVICE);
        projecao = gerenciador.getMediaProjection(resultado, dados);

        thread = new HandlerThread("captura");
        thread.start();
        handler = new Handler(thread.getLooper());

        projecao.registerCallback(new MediaProjection.Callback() {
            @Override
            public void onStop() {
                pararTudo();
            }
        }, handler);

        // 3) tela
        WindowManager wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        DisplayMetrics metricas = new DisplayMetrics();
        wm.getDefaultDisplay().getRealMetrics(metricas);
        largura = metricas.widthPixels;
        altura = metricas.heightPixels;
        densidade = metricas.densityDpi;

        modelo = Build.MANUFACTURER + " " + Build.MODEL;
        sdkInt = Build.VERSION.SDK_INT;

        pastaSessao = new File(pastaBase(this), "sessao_" + carimbo());
        if (!pastaSessao.exists() && !pastaSessao.mkdirs()) {
            stopSelf();
            return START_NOT_STICKY;
        }
        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                .putString(CHAVE_ULTIMA, pastaSessao.getAbsolutePath()).apply();

        registrarSessao();

        leitor = ImageReader.newInstance(largura, altura, PixelFormat.RGBA_8888, 2);
        leitor.setOnImageAvailableListener(this::aoChegarImagem, handler);

        display = projecao.createVirtualDisplay(
                "sessao", largura, altura, densidade,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                leitor.getSurface(), null, handler);

        return START_NOT_STICKY;
    }

    private void aoChegarImagem(ImageReader origem) {
        Image imagem = null;
        try {
            imagem = origem.acquireLatestImage();
            if (imagem == null) {
                return;
            }
            long agora = SystemClock.elapsedRealtime();
            if (agora - ultimoSalvo < intervaloMs) {
                return;              // ainda não deu o intervalo: descarta o frame
            }
            ultimoSalvo = agora;
            salvarFrame(imagem);
        } catch (Exception e) {
            // um frame perdido não pode derrubar a sessão
        } finally {
            if (imagem != null) {
                imagem.close();
            }
        }
    }

    private void salvarFrame(Image imagem) throws Exception {
        Image.Plane plano = imagem.getPlanes()[0];
        ByteBuffer buffer = plano.getBuffer();
        int pixelStride = plano.getPixelStride();
        int rowStride = plano.getRowStride();
        int preenchimento = rowStride - pixelStride * largura;

        Bitmap bruto = Bitmap.createBitmap(
                largura + preenchimento / pixelStride, altura, Bitmap.Config.ARGB_8888);
        bruto.copyPixelsFromBuffer(buffer);
        Bitmap recorte = Bitmap.createBitmap(bruto, 0, 0, largura, altura);

        ciclo++;
        File arquivo = new File(pastaSessao, String.format(Locale.US,
                "tela_%s_%03d.png", carimbo(), ciclo));

        try (FileOutputStream saida = new FileOutputStream(arquivo)) {
            recorte.compress(Bitmap.CompressFormat.PNG, 100, saida);
        } finally {
            bruto.recycle();
            recorte.recycle();
        }

        registrarCiclo(arquivo);
        atualizarNotificacao("Capturando — " + ciclo + " tela(s) salva(s)");
    }

    // ------------------------------------------------------------------ registros
    private void registrarSessao() {
        try (FileWriter f = new FileWriter(new File(pastaSessao, "sessao.json"))) {
            JSONObject o = new JSONObject();
            o.put("inicio", new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).format(new Date()));
            o.put("modelo", modelo);
            o.put("android_sdk", sdkInt);
            o.put("resolucao", largura + "x" + altura);
            o.put("intervalo_segundos", intervaloMs / 1000);
            f.write(o.toString(2));
        } catch (Exception ignorado) {
            // registro é acessório: não interrompe a captura
        }
    }

    private void registrarCiclo(File arquivo) {
        try (FileWriter f = new FileWriter(new File(pastaSessao, "registro.jsonl"), true)) {
            BatteryManager bateria = (BatteryManager) getSystemService(BATTERY_SERVICE);
            JSONObject o = new JSONObject();
            o.put("ciclo", ciclo);
            o.put("quando", new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).format(new Date()));
            o.put("modelo", modelo);
            o.put("android_sdk", sdkInt);
            o.put("bateria_pct", bateria != null
                    ? bateria.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) : -1);
            o.put("uptime_s", SystemClock.elapsedRealtime() / 1000);
            o.put("arquivo", arquivo.getName());
            o.put("bytes", arquivo.length());
            f.write(o.toString() + "\n");
        } catch (Exception ignorado) {
            // idem
        }
    }

    // --------------------------------------------------------------- notificação
    private void criarCanal() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel canal = new NotificationChannel(
                    CANAL_ID, "Sessão de captura", NotificationManager.IMPORTANCE_LOW);
            canal.setDescription("Aviso visível enquanto a tela está sendo capturada");
            NotificationManager gerenciador = getSystemService(NotificationManager.class);
            if (gerenciador != null) {
                gerenciador.createNotificationChannel(canal);
            }
        }
    }

    private Notification montarNotificacao(String texto) {
        Intent abrir = new Intent(this, MainActivity.class);
        PendingIntent piAbrir = PendingIntent.getActivity(this, 0, abrir,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        Intent parar = new Intent(this, CaptureService.class).setAction(ACAO_PARAR);
        PendingIntent piParar = PendingIntent.getService(this, 1, parar,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        Notification.Builder construtor = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? new Notification.Builder(this, CANAL_ID)
                : new Notification.Builder(this);

        return construtor
                .setContentTitle("Sessão — capturando a tela")
                .setContentText(texto)
                .setSmallIcon(android.R.drawable.ic_menu_camera)
                .setOngoing(true)
                .setContentIntent(piAbrir)
                .addAction(new Notification.Action.Builder(
                        null, "Parar", piParar).build())
                .build();
    }

    private void notificacaoInicial() {
        Notification n = montarNotificacao("Preparando a captura…");
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        } else {
            startForeground(NOTIF_ID, n);
        }
    }

    private void atualizarNotificacao(String texto) {
        NotificationManager gerenciador = getSystemService(NotificationManager.class);
        if (gerenciador != null) {
            gerenciador.notify(NOTIF_ID, montarNotificacao(texto));
        }
    }

    // --------------------------------------------------------------------- ciclo de vida
    private void pararTudo() {
        if (display != null) {
            display.release();
            display = null;
        }
        if (leitor != null) {
            leitor.close();
            leitor = null;
        }
        if (projecao != null) {
            projecao.stop();
            projecao = null;
        }
        stopForeground(true);
        stopSelf();
    }

    @Override
    public void onDestroy() {
        if (display != null) {
            display.release();
        }
        if (leitor != null) {
            leitor.close();
        }
        if (projecao != null) {
            projecao.stop();
        }
        if (thread != null) {
            thread.quitSafely();
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
