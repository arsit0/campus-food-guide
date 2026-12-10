Component({
  properties: { dishes: Array },
  methods: { open(event) { this.triggerEvent('open', event.currentTarget.dataset.id) } }
})
