package com.devgui01.sessao;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Tela principal: pede a autorização de captura do Android e manda o serviço
 * começar. Nada aqui roda escondido — o sistema exibe o aviso de captura e a
 * notificação do serviço fica visível o tempo todo.
 */
public class MainActivity extends Activity {

    private static final int REQ_CAPTURA = 1001;
    private static final int REQ_NOTIFICACAO = 1002;

    private MediaProjectionManager gerenciador;
    private EditText campoIntervalo;
    private TextView status;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        gerenciador = (MediaProjectionManager) getSystemService(MEDIA_PROJECTION_SERVICE);

        int margem = (int) (18 * getResources().getDisplayMetrics().density);
        LinearLayout raiz = new LinearLayout(this);
        raiz.setOrientation(LinearLayout.VERTICAL);
        raiz.setPadding(margem, margem, margem, margem);
        raiz.setGravity(Gravity.START);

        TextView titulo = new TextView(this);
        titulo.setText("Sessão");
        titulo.setTextSize(24);
        titulo.setPadding(0, 0, 0, margem / 2);
        raiz.addView(titulo);

        TextView explicacao = new TextView(this);
        explicacao.setText(
                "Captura a tela DESTE aparelho em intervalos e grava PNG + registro "
                + "em arquivos locais.\n\n"
                + "O Android vai pedir autorização para capturar a tela e manterá o "
                + "aviso na barra de notificações enquanto estiver rodando.\n\n"
                + "Nada é enviado para fora do aparelho.");
        explicacao.setPadding(0, 0, 0, margem);
        raiz.addView(explicacao);

        campoIntervalo = new EditText(this);
        campoIntervalo.setHint("intervalo em segundos");
        campoIntervalo.setText("30");
        campoIntervalo.setInputType(InputType.TYPE_CLASS_NUMBER);
        raiz.addView(campoIntervalo);

        Button iniciar = new Button(this);
        iniciar.setText("Iniciar captura");
        iniciar.setOnClickListener(v -> pedirPermissaoNotificacao());
        raiz.addView(iniciar);

        Button parar = new Button(this);
        parar.setText("Parar");
        parar.setOnClickListener(v -> {
            stopService(new Intent(this, CaptureService.class));
            atualizarStatus("Parado.");
        });
        raiz.addView(parar);

        status = new TextView(this);
        status.setPadding(0, margem, 0, 0);
        raiz.addView(status);

        setContentView(raiz);
        atualizarStatus("Parado.");
    }

    private void pedirPermissaoNotificacao() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFICACAO);
            return;
        }
        iniciarCaptura();
    }

    @Override
    public void onRequestPermissionsResult(int codigo, String[] permissoes, int[] resultados) {
        super.onRequestPermissionsResult(codigo, permissoes, resultados);
        // Mesmo negando a notificação, a captura funciona: só o aviso fica oculto
        // na barra (o sistema continua mostrando o indicador de captura).
        iniciarCaptura();
    }

    private void iniciarCaptura() {
        startActivityForResult(gerenciador.createScreenCaptureIntent(), REQ_CAPTURA);
    }

    @Override
    protected void onActivityResult(int codigo, int resultado, Intent dados) {
        super.onActivityResult(codigo, resultado, dados);
        if (codigo != REQ_CAPTURA) {
            return;
        }
        if (resultado != RESULT_OK || dados == null) {
            atualizarStatus("Você não autorizou a captura.");
            return;
        }

        int segundos;
        try {
            segundos = Integer.parseInt(campoIntervalo.getText().toString().trim());
        } catch (NumberFormatException e) {
            segundos = 30;
        }
        if (segundos < 5) {
            segundos = 5;
        }

        Intent servico = new Intent(this, CaptureService.class);
        servico.putExtra(CaptureService.EXTRA_RESULTADO, resultado);
        servico.putExtra(CaptureService.EXTRA_DADOS, dados);
        servico.putExtra(CaptureService.EXTRA_INTERVALO, segundos);

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(servico);
        } else {
            startService(servico);
        }
        atualizarStatus("Capturando a cada " + segundos + " s. O aviso fica na barra.");
    }

    private void atualizarStatus(String texto) {
        String pasta = CaptureService.pastaBase(this).getAbsolutePath();
        status.setText(texto + "\n\nPasta das capturas:\n" + pasta);
    }
}
