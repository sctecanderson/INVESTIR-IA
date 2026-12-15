/**
 * Uma chave de idempotência por TENTATIVA lógica: reenviar exatamente o mesmo conteúdo (ex.: após
 * falha de rede) reaproveita a chave — a API devolve o registro original sem duplicar. Conteúdo
 * diferente gera chave nova. Após sucesso, `clear()`.
 */
export class IdempotencyKeeper {
  private sig: string | null = null;
  private key: string | null = null;

  keyFor(signature: string): string {
    if (this.key === null || this.sig !== signature) {
      this.sig = signature;
      this.key = crypto.randomUUID();
    }
    return this.key;
  }
  clear() {
    this.sig = null;
    this.key = null;
  }
}
