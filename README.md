# IPTV EPG para Home Assistant

Lê o guia XMLTV do seu provedor de IPTV e cria o sensor `sensor.iptv_epg_programacao_agora`,
com o programa atual e o próximo de cada canal escolhido (atributo `canais`).

- Instale pelo Marketplace (HACS) como repositório personalizado, reinicie e adicione **IPTV EPG** em Configurações → Dispositivos e serviços.
- Cole o link do guia (fica só no seu Home Assistant).
- Canais: um por linha. Para forçar o canal do guia: `Globo SP = GLOBO SP FHD`.
- Serviços: `iptv_epg.buscar_canal` (lista nomes do guia) e `iptv_epg.atualizar`.

Exemplo de atributo:

```yaml
canais:
  Globo SP: {agora: Jornal Nacional, inicio: "20:30", fim: "21:15", progresso: 40, proximo: Novela, proximo_inicio: "21:15"}
nao_encontrados: []
```
