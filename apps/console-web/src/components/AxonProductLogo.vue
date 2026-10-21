<script setup lang="ts">
import { AXON_PRODUCT_LOGO_PREFIX } from '../lib/operator-persona-name';
</script>

<template>
  <span class="topbar-mockup__logo axon-product-logo" role="img" aria-label="Axon-X">
    <span class="topbar-mockup__logo-prefix" aria-hidden="true">{{ AXON_PRODUCT_LOGO_PREFIX }}</span>
    <img
      class="topbar-mockup__logo-mark axon-product-logo__x"
      src="/axon-x-mark-3d.png"
      alt=""
      aria-hidden="true"
      draggable="false"
    />
  </span>
</template>
