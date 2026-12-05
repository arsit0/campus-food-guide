Component({
  properties: { food: Object, saved: Boolean },
  methods: {
    open() { this.triggerEvent('open', this.data.food.id) },
    favorite() { this.triggerEvent('favorite', this.data.food.id) },
    tag(event) { this.triggerEvent('tag', event.currentTarget.dataset.tag) }
  }
})
