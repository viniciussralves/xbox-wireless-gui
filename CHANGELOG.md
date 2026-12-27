# Changelog

Todas as mudanças relevantes deste projeto seguem um formato simples,
inspirado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [0.4.2] — 2026-12-27

### Alterado
- Interface redesenhada com visual gamer: tema escuro próprio com verde Xbox,
  menu lateral e painel inicial com o controle, que acende ao conectar.
- O painel inicial ganhou um botão direto para conectar ou testar o controle.
- Os cartões mostram o modelo do controle; o testador ilumina os botões
  apertados e o histórico de bateria tem escala.
- As explicações saíram da tela e aparecem num balão ao passar o mouse; só
  avisos de problema e informações de estado continuam escritos.
- O app usa sempre o tema escuro, mesmo com o sistema no tema claro.

## [0.4.1] — 2026-12-27

### Corrigido
- O teste de vibração não vibrava: a força dos motores chegava zerada ao
  driver, embora o app informasse que a vibração tinha sido enviada.

## [0.4.0] — 2026-12-27

### Corrigido
- Regra udev: a permissão de `pairing` e `poweroff` do dongle não era aplicada
  no boot, porque o evento `bind` não estava coberto. Quem já instalou a regra
  precisa instalá-la de novo (botão “Ajustar”).
- Helper D-Bus: prazos em milissegundos e consulta ao polkit num formato
  aceito; antes, toda chamada era negada.
- A barra de notificação não some mais logo após o pareamento, e um aviso
  fechado não volta sozinho.
- Modo segundo plano respeita as opções de notificação e de bateria baixa.
- Renomear atualiza o cartão; o perfil de LED volta após a reconexão; um
  controle não herda a bateria de outro dispositivo.
- Volume e mute mostram o estado real; erros do `pactl` e sucessos do
  `bluetoothctl` são reconhecidos.
- Atualização periódica e API D-Bus não travam mais a janela.
- `--verbose` e `--poweroff` com valor inválido não quebram o programa.
- Repositório sem release não aparece mais como falha na verificação.
- Controle conectado sem driver de gamepad agora é explicado na tela.
- `.mo` em inglês atualizado.

### Interface
- Abas no cabeçalho (embaixo em janelas estreitas); a janela funciona a partir
  de 360 px e não tem mais rolagem dentro de rolagem.
- O resumo ficou compacto e só na aba Início, sem repetir ações.
- O estado vazio dos controles voltou a aparecer.
- Bateria estimada é mostrada como nível, nunca como porcentagem.
- Saída e microfone identificados, com volume e mudo rotulados.
- Ajustes divididos em grupos; textos sem caminhos do sistema.
- Testador mostra a leitura sem rolar e identifica o botão Xbox.

### Controles e testador
- O testador desenha o controle de acordo com o modelo conectado (Xbox One ou
  Series), com o botão Share só no Series.
- Cartão do controle com ícones, botões da mesma largura e o nome do modelo.
- Mensagens sem jargão (“pareamento ligado” no lugar de `pairing=ativado`).

### Alterado
- Diagnóstico oculta MAC, número de série e a pasta pessoal.
- Helper privilegiado mais restrito (LED, wakeup e permissões).
- Testador e histórico movidos para `src/ui/`; código sem uso removido.
- Dependências que faltavam nos pacotes (`libnotify`, cairo); no Debian os
  serviços opcionais deixam de ser habilitados na instalação.
- CI monta os pacotes deb, RPM e Arch; versões de Actions e `ruff` fixadas.

## [0.3.0] — 2026-11-07

### Adicionado
- Atualização orientada a eventos com `Gio.FileMonitor` e sinais do UPower,
  mantendo o polling como fallback.
- Helper D-Bus root com autorização polkit dedicada (`com.github.xbox-wireless-gui.helper`)
  e fallback para o helper/pkexec antigo.
- API D-Bus de sessão `com.github.xboxwirelessgui.Control1` com
  `GetStatus`, `Refresh`, `Present`, `SetPairing`, `SetLed` e `Poweroff`.
- Histórico de bateria via `UPower.GetHistory`, com janela e gráfico.
- Logging rotativo em `~/.local/state/xbox-wireless-gui/app.log`, opção
  `--verbose` e log recente no diagnóstico.
- Acessibilidade: rótulos em botões de ícone, descrição acessível do
  testador e atalhos Ctrl+R/Ctrl+D/Ctrl+Q/F1.
- Serviço de usuário em segundo plano (`--background`) para notificações
  e reaplicação de perfis de LED.
- Integração com input-remapper na interface.
- Empacotamento Debian e AUR; unidades systemd, política D-Bus e
  serviço de ativação por D-Bus.
- Design system consistente: headers, margens, painéis, botões, ícones e
  janelas secundárias padronizados; testador e histórico no mesmo estilo.
- Testes para os novos módulos e fluxos (248 testes).

### Corrigido
- Caminhos/interface D-Bus válidos (sem hífen em object path/interface).
- Convenção de nome de interface e registro de objeto D-Bus.

## [0.2.0] — 2026-11-07

### Adicionado
- Desligar controle individual ou todos via `poweroff` do xone.
- Bateria por nível quando o UPower não fornece percentual confiável.
- Mapeamento de bateria por serial (`evdev.uniq` ↔ UPower `serial`).
- Diagnóstico copiável com kernel, driver, Secure Boot, firmware, udev,
  evdev, UPower, áudio e clientes ativos.
- CLI `--status`, `--status --json`, `--diagnose`, `--pair`, `--poweroff`
  e `--led`.
- Notificações de conexão/desconexão e bateria baixa.
- Pairing com desligamento automático configurável.
- Áudio/headset do xone (sinks/sources, padrão, volume e mute via pactl).
- Perfis de LED por serial, reaplicados quando o controle reconecta.
- Bluetooth: listar controles pareados no BlueZ, conectar e confiar.
- Teste separado dos motores forte/fraco do rumble.
- Testador com log de eventos evdev, botões desconhecidos e cópia do estado.
- Wakeup do PC pelo controle (sysfs do adaptador USB).
- Preferências: notificações, intervalo de refresh, aviso de bateria baixa,
  pairing auto-off e restauração de padrões.
- Documentação: README, CHANGELOG, CONTRIBUTING, SECURITY, templates de
  issue/PR e screenshot no AppStream.
- Testes para áudio, Bluetooth, diagnóstico, perfis, poweroff, wakeup,
  CLI e novos fluxos de UI.

### Corrigido
- xow instalado mas parado não é mais exibido como driver ativo.
- Dongle presente sem driver agora é diagnosticado como tal.
- `active_clients` mostra apenas os slots realmente ativos.
- Estado do driver USB mostra o driver da interface (`xone-dongle`), não `usb`.
- Cobertura de testes mantida acima de 95%.

## [0.1.0] — 2026-10-18

- Primeira versão pública: GTK4/Libadwaita, xone/xow, pairing, LED,
  bateria via UPower, rumble, testador, firmware, permissões, i18n,
  AppData, man page e empacotamento Fedora/COPR.
