from backend.ui_dispatch import UiDispatcher
"""Desktop settings: update checks, explicit shortcut, tray opt-in and backup recovery."""
from pathlib import Path
from tkinter import filedialog, messagebox
import sys
import threading
import webbrowser
import customtkinter as ctk

from backend.app_lifecycle import (
    APP_VERSION, carregar_preferencias, salvar_preferencias,
    verificar_release_estavel, baixar_atualizacao_verificada,
    preparar_atualizacao_manual,
)
from backend.release_channel import RELEASE_PAGE
from backend.backup_sqlite import (
    verificar_manifesto_sqlite, preparar_restauracao_sqlite,
)
from config.tema_cripto import (
    BG_SURFACE,BG_CARD,BG_INPUT,BORDER,BTC_ORANGE,
    CYAN,TEXT_PRIMARY,TEXT_SECONDARY,NEON_RED,
)


class JanelaAplicativo(ctk.CTkToplevel):
    def __init__(self, parent, data_manager, *, ao_restaurar=None,
                 ao_alterar_preferencia=None, ao_instalar=None):
        super().__init__(parent)
        self.transient(parent)
        self._tasks = UiDispatcher(self)
        self.title("DCA Monitor · Aplicativo e manutenção")
        self.geometry("960x720+70+45")
        self.minsize(780,560)
        self._db=data_manager
        self._on_restore=ao_restaurar
        self._on_pref=ao_alterar_preferencia
        self._on_install=ao_instalar
        self._manifesto_escolhido=None
        self._atualizacao_encontrada=None
        self._download_verificado=None
        self._pref=carregar_preferencias(self._db._store.diretorio)
        self.configure(fg_color=BG_SURFACE)
        wrap=ctk.CTkScrollableFrame(
            self,fg_color="transparent",scrollbar_button_color=BORDER,
        )
        wrap.pack(fill="both",expand=True,padx=12,pady=12)
        ctk.CTkLabel(
            wrap,text="APLICATIVO  ·  PREFERÊNCIAS E MANUTENÇÃO",
            font=ctk.CTkFont("Segoe UI",19,"bold"),text_color=BTC_ORANGE,
        ).pack(anchor="w",padx=8,pady=(6,12))

        updates=self._box(wrap,"Atualizações voluntárias")
        ctk.CTkLabel(
            updates,text=f"Versão instalada: {APP_VERSION}",
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w",padx=12,pady=4)
        self.status_atualizacao=self._texto(
            updates,
            "Não verificado. Consultaremos apenas GitHub Releases estáveis, "
            "nunca branches ou PRs. Nenhuma atualização é baixada automaticamente.",
        )
        self._btn_verificar_atualizacao = ctk.CTkButton(
            updates,text="Verificar atualizações",fg_color=BG_INPUT,
            command=self._verificar_atualizacoes,
        )
        self._btn_verificar_atualizacao.pack(anchor="w",padx=12,pady=(7,4))
        ctk.CTkButton(
            updates, text="Abrir downloads oficiais no GitHub", fg_color=BG_INPUT,
            command=lambda: webbrowser.open(RELEASE_PAGE),
        ).pack(anchor="w", padx=12, pady=4)
        self._btn_instalar=ctk.CTkButton(
            updates,text="Baixar atualização",
            state="disabled",fg_color=BG_INPUT,
            command=self._baixar_atualizacao,
        )
        self._btn_instalar.pack(anchor="w",padx=12,pady=(4,12))
        self._btn_backup_atualizacao=ctk.CTkButton(updates,text='Preparar atualização (backup recuperável)',
            state='disabled',fg_color=BG_INPUT,command=self._preparar_atualizacao)
        self._btn_backup_atualizacao.pack(anchor='w',padx=12,pady=4)
        self._btn_aplicar=ctk.CTkButton(updates,text='Instalar atualização e reabrir',
                      state='disabled',fg_color=BTC_ORANGE,text_color=BG_SURFACE,
                      command=self._instalar_atualizacao)
        self._btn_aplicar.pack(anchor='w',padx=12,pady=4)
        self._texto(updates,'No Windows, a instalação cria uma pasta para a nova versão, '
                    'testa um backup e reabre o aplicativo com seus dados. '
                    'O atalho só muda após a confirmação de abertura. '
                    'No Linux, a troca da pasta continua manual.')

        shortcuts=self._box(wrap,"Atalhos do Windows")
        self.status_atalho=self._texto(
            shortcuts,
            "O Windows cria o atalho da Área de Trabalho na primeira abertura. "
            "Use os botões para recriá-lo ou adicioná-lo ao Menu Iniciar nesta instalação.",
        )
        frozen=getattr(sys,"frozen",False)
        preview=(Path(sys.executable).parent/"DCA-PREVIEW-MODE").is_file()
        enabled=sys.platform=="win32" and frozen and not preview
        self.btn_atalho=ctk.CTkButton(
            shortcuts,text="Criar atalho na Área de Trabalho",
            state="normal" if enabled else "disabled",
            fg_color=BTC_ORANGE,text_color=BG_SURFACE,
            command=self._criar_atalho,
        )
        self.btn_atalho.pack(anchor="w",padx=12,pady=(7,5))
        self.btn_menu_iniciar=ctk.CTkButton(
            shortcuts,text="Criar atalho no Menu Iniciar",
            state="normal" if enabled else "disabled",
            fg_color=BG_INPUT,
            command=lambda: self._criar_atalho(menu_iniciar=True),
        )
        self.btn_menu_iniciar.pack(anchor="w",padx=12,pady=(5,12))
        if not enabled:
            self.status_atalho.configure(
                text="Atalhos operacionais disponíveis apenas após instalar "
                "uma versão Windows homologada; este é um ambiente de desenvolvimento.",
            )

        second=self._box(wrap,"Segundo plano (Windows)")
        self.variavel_bandeja=ctk.BooleanVar(
            value=self._pref["minimizar_para_bandeja"],
        )
        self._switch=ctk.CTkSwitch(
            second,variable=self.variavel_bandeja,
            text="Ao fechar a janela, minimizar para a bandeja",
            command=self._alternar_bandeja,
            fg_color=BG_INPUT,progress_color=BTC_ORANGE,
            text_color=TEXT_PRIMARY,
        )
        self._switch.pack(anchor="w",padx=12,pady=(9,6))
        if sys.platform != 'win32':
            self._switch.configure(state='disabled')
        self._texto(
            second,
            "Desativado por padrão. Na bandeja: Abrir, Atualizar cotações, "
            "Sair completamente. Não inicia com o Windows nem negocia cripto.",
        ).pack_configure(pady=(0,12))

        evidencias=self._box(wrap,"Histórico documental completo · conciliação")
        self.status_historico=self._texto(
            evidencias,
            "Aceita CSV documental da Binance/Mercado Pago com origem, taxas por ativo "
            "e transações de custódia. CONFERE e ARQUIVA uma cópia; não altera "
            "operações, saldos ou lucros da carteira até conciliação auditada.",
        )
        self._btn_historico=ctk.CTkButton(
            evidencias,text="Conferir e arquivar CSV documental",
            fg_color=BG_INPUT,command=self._conferir_historico,
        )
        self._btn_historico.pack(anchor="w",padx=12,pady=(5,12))
        self._btn_conciliar_historico=ctk.CTkButton(
            evidencias,text="Conferir saldos históricos e exportar CSV",
            fg_color=BTC_ORANGE,text_color=BG_SURFACE,
            command=self._conciliar_saldos_historicos,
        )
        self._btn_conciliar_historico.pack(anchor="w",padx=12,pady=(0,12))
        self._btn_livro_documental=ctk.CTkButton(
            evidencias,text="Preparar banco histórico separado (SQLite)",
            fg_color=BG_INPUT,command=self._preparar_livro_historico,
        )
        self._btn_livro_documental.pack(anchor="w",padx=12,pady=(0,12))
        self._btn_cruzar_recuperacao=ctk.CTkButton(
            evidencias,text="Conferir MEU backup DCA contra o histórico",
            fg_color=BTC_ORANGE,text_color=BG_SURFACE,
            command=self._auditar_backup_historico,
        )
        self._btn_cruzar_recuperacao.pack(anchor="w",padx=12,pady=(0,12))
        self._btn_monitor_historico=ctk.CTkButton(
            evidencias,text="ABRIR MONITOR HISTÓRICO · saldos e cotações atuais",
            fg_color=BTC_ORANGE,text_color=BG_SURFACE,
            command=self._abrir_monitor_historico,
        )
        self._btn_monitor_historico.pack(anchor="w",padx=12,pady=(0,12))

        recovery=self._box(wrap,"Backup e recuperação segura do SQLite")
        self.status_backup=self._texto(
            recovery,
            "Verifique backups e seus hashes. Restaurar exige encerrar o "
            "aplicativo e confirmar a manutenção em janela separada.",
        )
        row=ctk.CTkFrame(recovery,fg_color="transparent")
        row.pack(anchor="w",padx=12,pady=8)
        ctk.CTkButton(
            row,text="Conferir backups",fg_color=BG_INPUT,
            command=self._verificar_backups,
        ).pack(side="left",padx=(0,8))
        ctk.CTkButton(
            row,text="Preparar cópia de recuperação",
            fg_color=BG_INPUT,command=self._preparar_recuperacao,
        ).pack(side="left",padx=8)
        ctk.CTkButton(recovery,text="Exportar pacote portátil de recuperação",
            fg_color=BG_INPUT,command=self._exportar_pacote).pack(anchor="w",padx=12,pady=6)
        ctk.CTkButton(recovery,text="Escolher destino independente de backup",
            fg_color=BG_INPUT,command=self._escolher_backup_externo).pack(anchor="w",padx=12,pady=6)
        self._btn_restaurar=ctk.CTkButton(
            recovery,text="Fechar aplicativo e ativar recuperação",
            fg_color=BTC_ORANGE,text_color=BG_SURFACE,
            state="disabled",command=self._pedir_restauracao,
        )
        self._btn_restaurar.pack(anchor="w",padx=12,pady=(4,13))
        self._verificar_backups()

    def _box(self,parent,title):
        box=ctk.CTkFrame(
            parent,fg_color=BG_CARD,border_color=BORDER,border_width=1,
        )
        box.pack(fill="x",padx=8,pady=(0,12))
        ctk.CTkLabel(
            box,text=title,text_color=BTC_ORANGE,
            font=ctk.CTkFont("Segoe UI",13,"bold"),
        ).pack(anchor="w",padx=12,pady=(10,6))
        return box

    def _texto(self,parent,value):
        lbl=ctk.CTkLabel(
            parent,text=value,text_color=TEXT_SECONDARY,
            wraplength=820,justify="left",anchor="w",
        )
        lbl.pack(fill="x",padx=12,pady=4)
        return lbl

    def _verificar_atualizacoes(self):
        self._btn_verificar_atualizacao.configure(state="disabled")
        self._atualizacao_encontrada = None
        self._download_verificado = None
        self._btn_backup_atualizacao.configure(state='disabled')
        self._btn_aplicar.configure(state='disabled')
        self._btn_instalar.configure(state="disabled")
        self.status_atualizacao.configure(text="Verificando releases oficiais...")
        def tarefa():
            result = verificar_release_estavel()
            def complete():
                if not self.winfo_exists():
                    return
                self._btn_verificar_atualizacao.configure(state="normal")
                self._atualizacao_encontrada = (
                    result if result.get("download_disponivel") else None
                )
                self._btn_instalar.configure(
                    state="normal" if self._atualizacao_encontrada else "disabled")
                self.status_atualizacao.configure(text=result["mensagem"])
            self._tasks.post(complete)
        self._tasks.run(tarefa)

    def _baixar_atualizacao(self):
        info = self._atualizacao_encontrada
        if info is None:
            return
        pacote = info["pacote"]
        if not messagebox.askyesno(
            "Baixar atualização verificada",
            f"Baixar {pacote['nome']} do GitHub oficial?\n\n"
            "Após verificar SHA-256, você decidirá quando instalar. "
            "O aplicativo e seu banco de dados não serão substituídos agora.",
            parent=self,
        ):
            return
        target = filedialog.asksaveasfilename(
            parent=self, title="Salvar atualização verificada",
            initialfile=pacote["nome"],
            defaultextension=".zip" if sys.platform=="win32" else ".gz",
            filetypes=[("Atualização do DCA", "*.zip *.gz"), ("Todos", "*.*")],
        )
        if not target:
            return
        self._btn_instalar.configure(state="disabled")
        self.status_atualizacao.configure(text="Baixando e verificando SHA-256...")
        def task():
            try:
                result = baixar_atualizacao_verificada(info, Path(target))
                error = None
            except Exception as exc:
                result, error = None, str(exc)
            def completed():
                if not self.winfo_exists():
                    return
                self._btn_instalar.configure(state="normal")
                if error:
                    self.status_atualizacao.configure(
                        text="Download não concluído: " + error)
                else:
                    self._download_verificado=(info,result['arquivo'])
                    self._btn_backup_atualizacao.configure(state='normal')
                    if sys.platform == 'win32' and getattr(sys,'frozen',False) and self._on_install:
                        self._btn_aplicar.configure(state='normal')
                    self.status_atualizacao.configure(
                        text="Download e SHA-256 verificados em "
                        + result["arquivo"] +
                        ". Agora você pode instalar e reabrir no Windows, "
                        "ou preparar um backup para troca manual. Seus dados continuam intactos.")
            self._tasks.post(completed)
        self._tasks.run(task)

    def _preparar_atualizacao(self):
        if not self._download_verificado:
            return
        if not messagebox.askyesno('Preparar atualização',
            'Criar e testar um backup portátil antes da instalação manual? '
            'Nenhum executável será substituído.',parent=self):
            return
        target=filedialog.asksaveasfilename(parent=self,title='Salvar backup portátil recuperável',
            defaultextension='.zip',initialfile='DCA-antes-atualizacao.zip',filetypes=[('Backup DCA','*.zip')])
        if not target:
            return
        info,path=self._download_verificado
        self._btn_backup_atualizacao.configure(state='disabled')
        def worker():
            try:
                result=preparar_atualizacao_manual(info,path,self._db.arquivo_db,Path(target))
                text=result['mensagem']+' Backup: '+result['backup']['pacote']
            except Exception as exc:
                text='Preparação recusada. Preserve a instalação atual: '+str(exc)
            def done():
                self.status_atualizacao.configure(text=text)
                self._btn_backup_atualizacao.configure(state='normal')
            self._tasks.post(done)
        self._tasks.run(worker)

    def _instalar_atualizacao(self):
        if not self._download_verificado or not self._on_install:
            return
        if not messagebox.askyesno('Instalar atualização',
                'Fechar o DCA, criar e testar um backup da carteira e abrir a nova versão? '
                'Se a preparação falhar, os arquivos serão preservados. '
                'Não há restauração automática do banco.', parent=self):
            return
        info, archive = self._download_verificado
        self._btn_aplicar.configure(state='disabled')
        self._btn_instalar.configure(state='disabled')
        self.status_atualizacao.configure(text='Verificando e preparando a nova versão...')
        def worker():
            try:
                from backend.update_install import preparar_instalacao
                result = preparar_instalacao(info, archive, self._db.arquivo_db)
                error = None
            except Exception as exc:
                result, error = None, str(exc)
            def done():
                if not self.winfo_exists():
                    return
                if error:
                    self.status_atualizacao.configure(text='Instalação recusada: ' + error)
                    self._btn_aplicar.configure(state='normal')
                    return
                try:
                    from backend.update_install import iniciar_instalacao
                    iniciar_instalacao(result['acao'])
                except Exception as exc:
                    self.status_atualizacao.configure(text='Auxiliar não iniciou: ' + str(exc))
                    self._btn_aplicar.configure(state='normal')
                    return
                self._on_install()
            self._tasks.post(done)
        self._tasks.run(worker)

    def _criar_atalho(self, *, menu_iniciar=False):
        destino = "no Menu Iniciar" if menu_iniciar else "na Área de Trabalho"
        if not messagebox.askyesno(
            "Criar atalho",
            f"Criar um atalho para a instalação atual {destino}?",
            parent=self,
        ):
            return
        try:
            if menu_iniciar:
                from config.install import install_menu_iniciar_windows as instalar
            else:
                from config.install import install_windows as instalar
            resultado=instalar()
            self.status_atalho.configure(
                text=f"{resultado['status']} Local: {resultado['atalho']}",
                text_color=CYAN,
            )
        except Exception as exc:
            messagebox.showerror("Atalho não criado",str(exc),parent=self)

    def _alternar_bandeja(self):
        new=bool(self.variavel_bandeja.get())
        try:
            saved=salvar_preferencias(
                {"minimizar_para_bandeja":new},
                self._db._store.diretorio,
            )
            self._pref=saved
            if self._on_pref:
                self._on_pref(saved)
        except Exception as exc:
            self.variavel_bandeja.set(not new)
            messagebox.showerror("Preferência não salva",str(exc),parent=self)

    def _conferir_historico(self):
        """Seleção Tk na thread gráfica; leitura/cópia no worker sem tocar SQLite."""
        caminho=filedialog.askopenfilename(
            parent=self,title="Escolher histórico documental (NÃO CSV legado)",
            filetypes=[("CSV documental","*.csv"),("Todos","*.*")],
        )
        if not caminho:
            return
        self._btn_historico.configure(state="disabled")
        self.status_historico.configure(text="Verificando identidade e documentação...",text_color=CYAN)
        def worker():
            try:
                from backend.historical_evidence import validar_historico_documental
                resultado=validar_historico_documental(Path(caminho))
                erro=None
            except Exception as exc:
                resultado,erro=None,str(exc)
            def concluido():
                if not self.winfo_exists():
                    return
                if erro:
                    self._btn_historico.configure(state="normal")
                    self.status_historico.configure(text="Histórico recusado: "+erro,text_color=NEON_RED)
                    return
                if not messagebox.askyesno(
                    "Arquivar evidência documental",
                    f"Eventos verificados: {resultado['quantidade']}.\\n"
                    f"Fontes: {', '.join(resultado['fontes'])}.\\n"
                    f"SHA-256: {resultado['sha256']}\\n\\n"
                    "Será arquivada uma cópia em Dados/evidencias, sem modificar "
                    "o banco SQLite nem o patrimônio. Continuar?",parent=self,
                ):
                    self._btn_historico.configure(state="normal")
                    self.status_historico.configure(text="Conferência concluída; arquivamento cancelado.")
                    return
                def copiar():
                    try:
                        from backend.historical_evidence import arquivar_historico_documental
                        copia=arquivar_historico_documental(
                            Path(caminho),Path(self._db._store.diretorio),resultado["sha256"],
                        )
                        mensagem=("Histórico preservado: "+str(copia["quantidade"])+
                                  " eventos. Arquivo: "+copia["copia"]+
                                  ". O cálculo financeiro ainda NÃO foi modificado.")
                        falha=False
                    except Exception as exc:
                        mensagem, falha="Cópia não concluída: "+str(exc), True
                    def encerrar():
                        if self.winfo_exists():
                            self.status_historico.configure(
                                text=mensagem,text_color=NEON_RED if falha else CYAN)
                            self._btn_historico.configure(state="normal")
                    self._tasks.post(encerrar)
                self._tasks.run(copiar)
            self._tasks.post(concluido)
        self._tasks.run(worker)

    def _conciliar_saldos_historicos(self):
        """Analisar e exportar uma prévia separada, SEM substituir a carteira."""
        origem=filedialog.askopenfilename(
            parent=self,title="Selecione histórico documental integral",
            filetypes=[("CSV documental","*.csv")],
        )
        if not origem:
            return
        self._btn_conciliar_historico.configure(state="disabled")
        self.status_historico.configure(
            text="Conciliando por ativo e custódia; nenhum saldo operacional será alterado.",
            text_color=CYAN,
        )
        def worker():
            try:
                from backend.historical_reconciliation import reconciliar_historico_documental
                result=reconciliar_historico_documental(Path(origem))
                error=None
            except Exception as exc:
                result,error=None,str(exc)
            def done():
                if not self.winfo_exists():
                    return
                self._btn_conciliar_historico.configure(state="normal")
                if error:
                    self.status_historico.configure(text="Conciliação recusada: "+error,text_color=NEON_RED)
                    return
                resumo=(
                    f"Eventos verificados: {result['eventos_documentais']}. "
                    f"Saldos separados: {len(result['saldos'])}. "
                    f"Custódias com saldo negativo: {len(result['negativos_finais'])}; "
                    f"com lacunas históricas: {len(result['negativos_em_alguma_data'])}. "
                    "Nenhum registro do DCA foi alterado. "
                    "Esse resultado é apenas uma PRÉVIA documental."
                )
                self.status_historico.configure(
                    text=resumo,text_color=NEON_RED if result['negativos_finais'] else CYAN,
                )
                if not messagebox.askyesno(
                    "Exportar prévia documental",
                    resumo+"\\n\\nDeseja salvar o CSV de saldos para conferência? "
                    "Ele NÃO será importado nem alterará sua carteira.",parent=self,
                ):
                    return
                destino=filedialog.asksaveasfilename(
                    parent=self,title="Salvar relatório separado de saldos",
                    initialfile="DCA-saldos-historicos-CONFERIR.csv",
                    defaultextension=".csv",filetypes=[("CSV de relatório","*.csv")],
                    confirmoverwrite=False,
                )
                if not destino:
                    return
                try:
                    from backend.historical_reconciliation import exportar_saldos_documentais
                    salvo=exportar_saldos_documentais(result,Path(destino))
                    self.status_historico.configure(
                        text=resumo+" Relatório separado: "+str(salvo),
                        text_color=NEON_RED if result["negativos_finais"] else CYAN,
                    )
                except Exception as exc:
                    messagebox.showerror("CSV não exportado",str(exc),parent=self)
            self._tasks.post(done)
        self._tasks.run(worker)

    def _preparar_livro_historico(self):
        """Materializa evento por evento em arquivo distinto do banco financeiro."""
        origem=filedialog.askopenfilename(
            parent=self,title="Escolher histórico documental completo",
            filetypes=[("CSV documental","*.csv")],
        )
        if not origem:
            return
        if not messagebox.askyesno(
            "Banco documental separado",
            "Construir banco SQLite apenas de evidências, dentro de Dados/evidencias? "
            "O portfolio.sqlite3 e os saldos do painel NÃO serão alterados. "
            "Operações sem origem comprovada continuarão pendentes.",parent=self,
        ):
            return
        self._btn_livro_documental.configure(state="disabled")
        self.status_historico.configure(
            text="Verificando e consolidando histórico em banco independente...",
            text_color=CYAN,
        )
        def worker():
            try:
                from backend.historical_store import construir_livro_documental
                result=construir_livro_documental(
                    Path(origem),Path(self._db._store.diretorio),
                )
                texto=(
                    f"Banco documental criado e verificado: {result['eventos']} eventos. "
                    f"Pendências com saldo negativo: {len(result['pendencias'])}. "
                    f"Arquivo: {result['arquivo']}. "
                    "A carteira atual NÃO foi modificada."
                )
                error=False
            except Exception as exc:
                texto="Banco separado não gerado: "+str(exc)
                error=True
            def done():
                if self.winfo_exists():
                    self.status_historico.configure(
                        text=texto,text_color=NEON_RED if error else CYAN,
                    )
                    self._btn_livro_documental.configure(state="normal")
            self._tasks.post(done)
        self._tasks.run(worker)

    def _auditar_backup_historico(self):
        """Analisa pacote exportado sem tocar no SQLite atualmente aberto."""
        pacote=filedialog.askopenfilename(
            parent=self,title="Escolha DCA-Recuperacao.zip do seu DCA",
            filetypes=[("Backup DCA","*.zip")],
        )
        if not pacote:
            return
        historico=filedialog.askopenfilename(
            parent=self,title="Escolha o CSV histórico documental completo",
            filetypes=[("Histórico CSV","*.csv")],
        )
        if not historico:
            return
        self._btn_cruzar_recuperacao.configure(state="disabled")
        self.status_historico.configure(
            text="Conferindo hashes, SQLite e ordens documentadas...",
            text_color=CYAN,
        )
        def worker():
            try:
                from backend.recovery_crosscheck import auditar_backup_e_historico
                result=auditar_backup_e_historico(pacote,historico)
                error=None
            except Exception as exc:
                result,error=None,str(exc)
            def done():
                if not self.winfo_exists():
                    return
                self._btn_cruzar_recuperacao.configure(state="normal")
                if error:
                    self.status_historico.configure(
                        text="Backup/documentação recusados: "+error,text_color=NEON_RED)
                    return
                resumo=(
                    f"Backup verificado. SQLite: {result['operacoes_sqlite']} operações. "
                    f"Binance: {result['ordens_spot']} ordens Spot. "
                    f"Correspondências: {result['correspondencias']}. "
                    f"Faltantes no DCA: {result['ordens_spot_ausentes']}. "
                    f"Registros sem ordem Spot: {result['sem_spot']}; "
                    f"compras em outra moeda de cotação: {result['cotadas_nao_usdt']}. "
                    "Nenhum banco foi alterado."
                )
                self.status_historico.configure(text=resumo,text_color=CYAN)
                if not messagebox.askyesno(
                    "Salvar relatório de diferenças",
                    resumo+"\\n\\nExportar CSV de auditoria? "
                    "O CSV NÃO poderá ser importado como operações DCA.",
                    parent=self,
                ):
                    return
                destino=filedialog.asksaveasfilename(
                    parent=self,title="Salvar relatório de divergências",
                    initialfile="DCA-auditoria-backup-NAO-IMPORTAR.csv",
                    defaultextension=".csv",filetypes=[("Relatório CSV","*.csv")],
                    confirmoverwrite=False,
                )
                if not destino:
                    return
                try:
                    from backend.recovery_crosscheck import exportar_comparacao
                    exportar_comparacao(result,Path(destino))
                    self.status_historico.configure(
                        text=resumo+" Auditoria salva: "+destino,text_color=CYAN)
                except Exception as exc:
                    messagebox.showerror("Relatório não salvo",str(exc),parent=self)
            self._tasks.post(done)
        self._tasks.run(worker)

    def _abrir_monitor_historico(self):
        """Mostra quantidades documentadas e valores parciais; nunca grava P/L."""
        base=Path(self._db._store.diretorio)/"evidencias"
        evidencias=sorted(base.glob("historico-*.csv")) if base.is_dir() else []
        if len(evidencias)==1:
            origem=str(evidencias[0])
        else:
            origem=filedialog.askopenfilename(
                parent=self,title="Escolher histórico integral documentado (26 colunas)",
                filetypes=[("Histórico documental CSV","*.csv")],
            )
        if not origem:
            return
        self._btn_monitor_historico.configure(state="disabled")
        self.status_historico.configure(
            text="Reconstituindo posições comprovadas e consultando cotações atuais...",
            text_color=CYAN,
        )
        def worker():
            try:
                from datetime import datetime, timezone
                from backend.backend import PriceManager
                from backend.historical_reconciliation import reconciliar_historico_documental
                from backend.historical_live_monitor import calcular_painel_documental
                base=reconciliar_historico_documental(Path(origem))
                ativos=sorted({
                    r["ativo"] for r in base["saldos"]
                    if r["ativo"] not in ("BRL","USDT")
                    and r["saldo_algebrico"] not in ("0","0.0")
                })
                pm=PriceManager()
                pm.atualizar_precos(ativos)  # worker; lote Binance, falha sem inventar
                painel=calcular_painel_documental(
                    Path(origem),cotacoes_usdt=pm.precos_para_avaliacao(),
                    cambio_usdt_brl=pm.taxa_brl_para_avaliacao(),
                    instante_cotacoes=datetime.now(timezone.utc).isoformat(),
                )
                erro=None
            except Exception as exc:
                painel,erro=None,str(exc)
            def pronto():
                if not self.winfo_exists():
                    return
                self._btn_monitor_historico.configure(state="normal")
                if erro:
                    self.status_historico.configure(
                        text="Monitor documental indisponível: "+erro,
                        text_color=NEON_RED,
                    )
                    return
                self.status_historico.configure(
                    text=(f"Monitor: {painel['quantidade_ativos']} ativos, "
                          f"{len(painel['ativos_com_lacuna_custodia'])} com lacuna "
                          "de custódia. A carteira antiga não foi alterada."),
                    text_color=CYAN,
                )
                self._mostrar_monitor_historico(painel)
            self._tasks.post(pronto)
        self._tasks.run(worker)

    def _mostrar_monitor_historico(self,painel):
        """Janela explícita: valores parciais não são tratados como patrimônio."""
        from decimal import Decimal
        from tkinter import filedialog
        import csv
        import json
        janela=ctk.CTkToplevel(self)
        janela.title("DCA · Monitor histórico documentado — NÃO é lucro consolidado")
        janela.geometry("1110x740+90+60")
        janela.minsize(850,550)
        janela.transient(self)
        janela.configure(fg_color=BG_SURFACE)
        container=ctk.CTkFrame(janela,fg_color=BG_SURFACE)
        container.pack(fill="both",expand=True,padx=16,pady=14)

        def dinheiro(v,prefixo):
            return ("indisponível" if v is None else
                    prefixo+f"{Decimal(v):,.2f}".replace(",", "_")
                    .replace(".", ",").replace("_", "."))

        ctk.CTkLabel(
            container,text="HISTÓRICO RECONSTRUÍDO · DOCUMENTOS REAIS",
            text_color=BTC_ORANGE,font=ctk.CTkFont("Segoe UI",18,"bold"),
        ).pack(anchor="w",padx=8,pady=(6,8))
        ctk.CTkLabel(
            container,
            text=("Subtotais APENAS dos ativos com custódia e preços utilizáveis. "
                  "Não equivalem ao patrimônio total e NÃO corrigem o dashboard antigo."),
            text_color=NEON_RED,wraplength=1000,justify="left",
        ).pack(anchor="w",padx=8,pady=(0,8))
        ctk.CTkLabel(
            container,
            text=("Subtotal documentado e avaliável: "+
                  dinheiro(painel["subtotal_avaliavel_brl"],"R$ ")+"  |  "+
                  dinheiro(painel["subtotal_avaliavel_usdt"],"USDT ")+"  ·  "+
                  f"{painel['ativos_sem_valor_integral']} ativo(s) sem valor completo."),
            text_color=CYAN,wraplength=1000,justify="left",
            font=ctk.CTkFont("Segoe UI",14,"bold"),
        ).pack(anchor="w",padx=8,pady=(0,7))
        ctk.CTkLabel(
            container,
            text=("Custo histórico e lucro BRL: INDISPONÍVEIS onde faltam provas. "
                  "PTAX não substitui o preço executado de USDT. "
                  "Valores de BRL usam apenas a cotação atual USDT/BRL da corretora."),
            text_color=TEXT_SECONDARY,wraplength=1030,justify="left",
        ).pack(anchor="w",padx=8,pady=(0,10))
        caixa=ctk.CTkTextbox(
            container,fg_color=BG_INPUT,text_color=TEXT_PRIMARY,
            font=ctk.CTkFont("Consolas",12),wrap="none",
        )
        caixa.pack(fill="both",expand=True,padx=6,pady=6)
        caixa.insert("end",f"{'ATIVO':<10} {'QUANTIDADE DOCUMENTAL':>23}   "+
                    f"{'VALOR BRL PARCIAL':>21}   STATUS\n")
        caixa.insert("end","-"*105+"\n")
        for row in painel["ativos"]:
            if row["quantidade_documental"]=="0" and not row["pendencias_custodia"]:
                continue
            qtd=str(row["quantidade_documental"])
            valor=dinheiro(row["valor_brl"],"R$ ")
            linha=f"{row['ativo']:<10} {qtd:>23}   {valor:>21}   {row['estado']}\n"
            caixa.insert("end",linha)
            if (Decimal(row["compras_brutas_brl_binance"])>0 or
                    Decimal(row["vendas_brutas_brl_binance"])>0):
                caixa.insert("end",
                    "  ↳ Binance Spot BRL, valores BRUTOS: compras "+
                    dinheiro(row["compras_brutas_brl_binance"],"R$ ")+
                    "; vendas "+dinheiro(row["vendas_brutas_brl_binance"],"R$ ")+
                    " (NÃO é custo/lucro)\n")
            if (Decimal(row["compras_brutas_brl_mp_transcricao"])>0 or
                    Decimal(row["vendas_brutas_brl_mp_transcricao"])>0):
                caixa.insert("end",
                    "  ↳ Mercado Pago (transcrição), valores BRUTOS: compras "+
                    dinheiro(row["compras_brutas_brl_mp_transcricao"],"R$ ")+
                    "; vendas "+dinheiro(row["vendas_brutas_brl_mp_transcricao"],"R$ ")+
                    " (taxas desconhecidas)\n")
            if row["pendencias_custodia"]:
                for aviso in row["pendencias_custodia"]:
                    caixa.insert("end","  ↳ CONCILIAR: "+aviso+"\n")
        caixa.insert("end","\nFONTE: SHA-256 "+
                    painel["fonte_sha256"]+"\n")
        caixa.insert("end","Cotações consultadas UTC: "+
                    str(painel["instante_cotacoes_utc"])+"\n")
        caixa.insert("end","DADOS NÃO CERTIFICADOS POR SALDO FINAL DA CORRETORA. "+
                    "SEM LUCROS ESTIMADOS.\n")
        caixa.configure(state="disabled")

        def salvar():
            destino=filedialog.asksaveasfilename(
                parent=janela,defaultextension=".csv",
                initialfile="DCA-monitor-historico-PARCIAL-NAO-IMPORTAR.csv",
                title="Exportar MONITOR (não importar como compras e vendas)",
                filetypes=[("CSV","*.csv")],confirmoverwrite=False,
            )
            if not destino:
                return
            campos=("ativo","quantidade_documental","custodias","cotacao_atual_usdt",
                    "valor_usdt","valor_brl","estado","pendencias_custodia",
                    "lacuna_temporal","custo_historico_brl","lucro_prejuizo_brl",
                    "compras_brutas_brl_binance","vendas_brutas_brl_binance",
                    "compras_brutas_brl_mp_transcricao","vendas_brutas_brl_mp_transcricao")
            try:
                with Path(destino).open("x",encoding="utf-8-sig",newline="") as fp:
                    out=csv.DictWriter(fp,fieldnames=campos)
                    out.writeheader()
                    for item in painel["ativos"]:
                        linha={k:item[k] for k in campos}
                        linha["custodias"]=json.dumps(linha["custodias"],ensure_ascii=False)
                        linha["pendencias_custodia"]=json.dumps(
                            linha["pendencias_custodia"],ensure_ascii=False)
                        out.writerow(linha)
                messagebox.showinfo("Relatório exportado",
                    "Exportação independente: "+str(destino)+
                    "\nNenhum dado da carteira DCA foi substituído.",
                    parent=janela)
            except Exception as exc:
                messagebox.showerror("Exportação recusada",str(exc),parent=janela)
        ctk.CTkButton(
            container,text="Exportar quantidades e pendências (CSV separado)",
            fg_color=BTC_ORANGE,text_color=BG_SURFACE,command=salvar,
        ).pack(anchor="w",padx=8,pady=8)

    def _verificar_backups(self):
        folder=Path(self._db.arquivo_db).parent/"backups"/"sqlite"
        checked=[]
        invalid=[]
        for file in sorted(folder.glob("portfolio-*.json")) if folder.exists() else []:
            try:
                value=verificar_manifesto_sqlite(file)
                checked.append((file,value))
            except Exception as exc:
                invalid.append(f"{file.name}: {exc}")
        last=checked[-1][0].name if checked else "nenhum"
        message=(
            f"Backups íntegros: {len(checked)} · Mais recente: {last}. "
            + (f"ERRO em {len(invalid)} cópia(s): "+", ".join(invalid[:3])
               if invalid else "Nenhuma falha identificada.")
            + " Uma cópia externa é recomendada."
        )
        self.status_backup.configure(
            text=message,text_color=NEON_RED if invalid else TEXT_SECONDARY,
        )
        return checked,invalid

    def _preparar_recuperacao(self):
        base=Path(self._db.arquivo_db).parent/"backups"/"sqlite"
        manifest=filedialog.askopenfilename(
            title="Selecione o manifesto JSON de um backup verificado",
            initialdir=str(base),filetypes=[("Manifesto SQLite","*.json")],
            parent=self,
        )
        if not manifest:
            return
        try:
            info=verificar_manifesto_sqlite(Path(manifest))
        except Exception as exc:
            messagebox.showerror("Backup inválido",str(exc),parent=self)
            return
        destino=filedialog.asksaveasfilename(
            title="Salvar cópia de recuperação em arquivo SEPARADO",
            defaultextension=".sqlite3",
            initialfile="dca-recuperado.sqlite3",
            filetypes=[("Banco SQLite","*.sqlite3")],
            parent=self,
        )
        if not destino:
            return
        try:
            db=Path(self._db.arquivo_db).resolve()
            if Path(destino).resolve()==db:
                raise ValueError("Não é permitido usar o banco ativo como destino.")
            stage=preparar_restauracao_sqlite(Path(manifest),Path(destino))
            self._manifesto_escolhido=Path(manifest)
            self._btn_restaurar.configure(state="normal")
            self.status_backup.configure(
                text=f"Cópia recuperada e verificada: {stage['preparado']}. "
                "O banco operacional não foi substituído. Para ativar "
                "essa cópia será necessário fechar o aplicativo.",
                text_color=CYAN,
            )
        except Exception as exc:
            messagebox.showerror("Recuperação não preparada",str(exc),parent=self)

    def _escolher_backup_externo(self):
        target=filedialog.askdirectory(parent=self,title="Destino independente para cópias de segurança")
        if not target:return
        try:
            from backend.backup_policy import configurar_destino_independente,proteger_gravacao
            configurar_destino_independente(Path(self._db.arquivo_db).parent,target)
            proteger_gravacao(self._db.arquivo_db)
            self.status_backup.configure(text="Backup independente verificado em "+target+". Retenção: todas as cópias.",text_color=CYAN)
        except Exception as exc:messagebox.showerror("Backup independente pendente",str(exc),parent=self)

    def _exportar_pacote(self):
        destino=filedialog.asksaveasfilename(parent=self,title="Salvar pacote de recuperação",
            defaultextension=".zip",initialfile="DCA-Recuperacao.zip",filetypes=[("Pacote DCA","*.zip")])
        if not destino:return
        try:
            from backend.recovery_bundle import exportar_pacote
            result=exportar_pacote(self._db.arquivo_db,destino)
            self.status_backup.configure(text="Pacote portátil verificado: "+result["pacote"],text_color=CYAN)
        except Exception as exc:
            messagebox.showerror("Pacote não exportado",str(exc),parent=self)

    def _pedir_restauracao(self):
        if self._manifesto_escolhido is None or self._on_restore is None:
            return
        if not messagebox.askyesno(
            "Manutenção offline",
            "Fechar o programa, verificar novamente o manifesto e solicitar "
            "ativação do backup? O banco atual será preservado em rollback. "
            "Não há restauração automática sem sua confirmação.",
            parent=self,
        ):
            return
        self._on_restore(self._manifesto_escolhido)
