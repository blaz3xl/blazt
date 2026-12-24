// blazt: cada orden de OpenCode pasa por el guardián de memoria (cola, pausa y aviso con el motivo).
export default {
  id: "blazt",
  async setup(ctx) {
    await ctx.shell.hook("create.before", (event) => {
      if (!/(^|\/)(ba)?sh$/.test(event.shell || "bash")) return
      event.env.BASH_ENV = process.env.HOME + "/.local/lib/blazt/bashenv.sh"
      event.env.BLAZT_CLI = "opencode"
      event.env.BLAZT_ESPERA_MAX = "290"
      if (event.timeout > 0) event.timeout += 300000 // el tiempo en cola no se descuenta del de la orden
    })
  },
}
