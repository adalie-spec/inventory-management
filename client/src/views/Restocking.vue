<template>
  <div class="restocking">
    <div class="page-header">
      <div class="page-header-text">
        <h1>{{ t('restocking.title') }}</h1>
        <p>{{ t('restocking.description') }}</p>
      </div>
    </div>

    <div class="card budget-card">
      <div class="budget-header">
        <label class="budget-label" for="restock-budget">{{ t('restocking.budget') }}</label>
        <div class="budget-value">{{ formatBudget(budgetDisplay) }}</div>
      </div>
      <input
        id="restock-budget"
        v-model.number="budgetDisplay"
        class="budget-slider"
        type="range"
        :min="BUDGET_MIN"
        :max="BUDGET_MAX"
        :step="BUDGET_STEP"
        :style="{ '--fill': sliderFill }"
      />
      <div class="budget-scale">
        <span>{{ t('restocking.budgetMin') }}: {{ formatBudget(BUDGET_MIN) }}</span>
        <span>{{ t('restocking.budgetMax') }}: {{ formatBudget(BUDGET_MAX) }}</span>
      </div>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else>
      <div v-if="error" class="error" role="alert">{{ error }}</div>

      <div v-if="recommendations" :class="{ refreshing: stale }">
        <div class="stats-grid">
          <div class="stat-card info">
            <div class="stat-label">{{ t('restocking.summary.budget') }}</div>
            <div class="stat-value">{{ formatMoney(recommendations.budget) }}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">{{ t('restocking.summary.recommendedSpend') }}</div>
            <div class="stat-value">{{ formatMoney(recommendations.total_cost) }}</div>
          </div>
          <div class="stat-card success">
            <div class="stat-label">{{ t('restocking.summary.remainingBudget') }}</div>
            <div class="stat-value">{{ formatMoney(recommendations.remaining_budget) }}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">{{ t('restocking.summary.itemsToOrder') }}</div>
            <div class="stat-value">{{ items.length }}</div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">{{ t('restocking.recommendations') }} ({{ items.length }})</h3>
            <button
              type="button"
              class="place-order-btn"
              :disabled="!canSubmit"
              @click="placeOrder"
            >
              {{ submitting ? t('restocking.submitting') : t('restocking.placeOrder') }}
            </button>
          </div>

          <div v-if="orderError" class="error" role="alert">{{ orderError }}</div>
          <div v-if="lastOrder" class="confirmation" role="status">
            <div>
              <strong>{{ t('restocking.success', { orderNumber: lastOrder.order_number }) }}</strong>
              <span class="confirmation-details">
                {{ t('restocking.successDetails', { total: formatMoney(lastOrder.total_value), days: lastOrder.lead_time_days }) }}
              </span>
            </div>
            <router-link to="/orders" class="confirmation-link">{{ t('restocking.viewOrders') }}</router-link>
          </div>

          <div v-if="items.length === 0" class="empty-state">{{ t('restocking.empty') }}</div>
          <div v-else class="table-container">
            <table class="restock-table">
              <thead>
                <tr>
                  <th>{{ t('restocking.table.sku') }}</th>
                  <th>{{ t('restocking.table.name') }}</th>
                  <th>{{ t('restocking.table.warehouse') }}</th>
                  <th class="num">{{ t('restocking.table.onHand') }}</th>
                  <th class="num">{{ t('restocking.table.reorderPoint') }}</th>
                  <th class="num">{{ t('restocking.table.forecast') }}</th>
                  <th class="num">{{ t('restocking.table.recommendedQty') }}</th>
                  <th class="num">{{ t('restocking.table.unitCost') }}</th>
                  <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                  <th class="num">{{ t('restocking.table.leadTime') }}</th>
                  <th>{{ t('restocking.table.urgency') }}</th>
                  <th>{{ t('restocking.table.trend') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in items" :key="item.sku">
                  <td><strong>{{ item.sku }}</strong></td>
                  <td>{{ translateProductName(item.name) }}</td>
                  <td>{{ translateWarehouse(item.warehouse) }}</td>
                  <td class="num">{{ item.quantity_on_hand }}</td>
                  <td class="num">{{ item.reorder_point }}</td>
                  <td class="num">{{ item.forecasted_demand }}</td>
                  <td class="num"><strong>{{ item.recommended_qty }}</strong></td>
                  <td class="num">{{ formatUnitCost(item.unit_cost) }}</td>
                  <td class="num"><strong>{{ formatMoney(item.line_total) }}</strong></td>
                  <td class="num">{{ item.lead_time_days }}</td>
                  <td>
                    <span :class="['badge', item.urgent ? 'danger' : 'info']">
                      {{ item.urgent ? t('restocking.urgent') : t('restocking.normal') }}
                    </span>
                  </td>
                  <td>
                    <span :class="['badge', item.trend]">
                      {{ t(`trends.${item.trend}`) }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals, convertAmount } from '../utils/currency'

const BUDGET_MIN = 0
// Slider bounds in USD. In another currency they are scaled by the exchange rate, otherwise
// the yen slider would top out at about $3,300 and recommend nothing.
const BUDGET_MAX_USD = 500000
const BUDGET_STEP_USD = 5000
const BUDGET_DEFAULT_USD = 250000
const DEBOUNCE_MS = 250

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, translateProductName, translateWarehouse } = useI18n()

    // Display-currency units per USD (1 for USD, the JPY rate for JPY)
    const rateFor = (currency) => convertAmount(1, currency)

    // The slider value is expressed in the CURRENT display currency
    const budgetDisplay = ref(BUDGET_DEFAULT_USD * rateFor(currentCurrency.value))
    const BUDGET_MAX = computed(() => BUDGET_MAX_USD * rateFor(currentCurrency.value))
    const BUDGET_STEP = computed(() => BUDGET_STEP_USD * rateFor(currentCurrency.value))
    const recommendations = ref(null)
    const loading = ref(true) // first load only; later reloads keep the table visible
    const stale = ref(false) // slider moved / request in flight: displayed list may not match the slider
    const error = ref(null)
    const submitting = ref(false)
    const orderError = ref(null)
    const lastOrder = ref(null)

    let debounceTimer = null
    let requestSeq = 0 // id of the latest request; older responses are discarded
    let unmounted = false

    const items = computed(() => recommendations.value ? recommendations.value.items : [])

    // The API works in USD, the slider in the display currency (USD -> JPY is x rate).
    // Divide by the rate exposed by convertAmount so the rate stays defined in one place.
    // Not rounded to cents on purpose: formatCurrency multiplies back by the rate, and rounding
    // here would make the displayed yen budget drift (e.g. 250,000 -> 250,001).
    const toUsd = (displayAmount) => {
      if (currentCurrency.value === 'JPY') {
        return displayAmount / rateFor('JPY')
      }
      return displayAmount
    }

    const budgetUsd = computed(() => toUsd(budgetDisplay.value))

    // Amounts from the API are USD; formatCurrency converts to the display currency
    const formatMoney = (usd) => formatCurrency(usd, currentCurrency.value)
    const formatUnitCost = (usd) => formatCurrencyWithDecimals(usd, currentCurrency.value, 2)
    // Slider values are already in display currency: convert to USD first so formatCurrency
    // does not apply the exchange rate twice
    const formatBudget = (displayAmount) => formatMoney(toUsd(displayAmount))

    const sliderFill = computed(() => {
      const pct = ((budgetDisplay.value - BUDGET_MIN) / (BUDGET_MAX.value - BUDGET_MIN)) * 100
      return `${Math.min(100, Math.max(0, pct))}%`
    })

    const loadRecommendations = async () => {
      // Stale-response guard: a slower, earlier request must not overwrite a newer one
      const seq = ++requestSeq
      let failedReload = false
      try {
        const data = await api.getRestockRecommendations(budgetUsd.value)
        if (seq !== requestSeq || unmounted) return
        recommendations.value = data
        error.value = null
      } catch (err) {
        if (seq !== requestSeq || unmounted) return
        error.value = t('restocking.loadError')
        failedReload = true
        console.error('Failed to load restock recommendations:', err)
      } finally {
        if (seq === requestSeq && !unmounted) {
          loading.value = false
          // Still stale if the slider moved again (a debounced reload is pending), or if this
          // reload failed: the table then shows an older budget than the slider
          stale.value = debounceTimer !== null || failedReload
        }
      }
    }

    const cancelPendingReload = () => {
      if (debounceTimer !== null) {
        clearTimeout(debounceTimer)
        debounceTimer = null
      }
    }

    // Keep the same USD budget when the currency changes (rescales the slider value to the new
    // bounds). Registered before the debounce watcher so the reload sees the rebased value.
    watch(currentCurrency, (newCurrency, oldCurrency) => {
      const usd = budgetDisplay.value / rateFor(oldCurrency)
      budgetDisplay.value = Math.round(usd * rateFor(newCurrency))
    })

    // Debounce: wait for the slider to settle before hitting the API
    watch([budgetDisplay, currentCurrency], () => {
      stale.value = true
      cancelPendingReload()
      debounceTimer = setTimeout(() => {
        debounceTimer = null
        loadRecommendations()
      }, DEBOUNCE_MS)
    })

    const canSubmit = computed(() => {
      // Not while a reload is pending, otherwise the order would not match the slider
      return items.value.length > 0 && !submitting.value && !stale.value
    })

    const placeOrder = async () => {
      if (!canSubmit.value) return // also prevents double submit
      submitting.value = true
      orderError.value = null
      lastOrder.value = null
      try {
        // Send the budget the displayed list was computed with (echoed by the API),
        // so budget and items always belong together
        const order = await api.createRestockOrder({
          budget: recommendations.value.budget,
          items: items.value.map(item => ({ sku: item.sku, quantity: item.recommended_qty }))
        })
        if (unmounted) return
        lastOrder.value = order
        cancelPendingReload()
        await loadRecommendations()
      } catch (err) {
        if (unmounted) return
        // Keep the current list; show the server message when it is a plain string
        const detail = err.response && err.response.data && err.response.data.detail
        orderError.value = typeof detail === 'string' ? detail : t('restocking.orderError')
        console.error('Failed to place restock order:', err)
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadRecommendations)

    onBeforeUnmount(() => {
      unmounted = true
      cancelPendingReload()
    })

    return {
      t,
      BUDGET_MIN,
      BUDGET_MAX,
      BUDGET_STEP,
      budgetDisplay,
      recommendations,
      items,
      loading,
      stale,
      error,
      submitting,
      orderError,
      lastOrder,
      canSubmit,
      sliderFill,
      formatMoney,
      formatUnitCost,
      formatBudget,
      placeOrder,
      translateProductName,
      translateWarehouse
    }
  }
}
</script>

<style scoped>
/* ---- Budget control ---- */
/* Card padding and surface come from the shared .card */
.budget-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: baseline;
  gap: var(--space-2) var(--space-4);
  margin-bottom: var(--space-4);
}

/* Same look as .stat-label */
.budget-label {
  color: var(--color-text-muted);
  font-size: .75rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: .05em;
}

.budget-value {
  font-size: 2rem;
  line-height: 1.2;
  font-weight: 700;
  color: var(--color-text);
  letter-spacing: -0.025em;
}

/* Range slider: filled portion up to the thumb is primary, remainder neutral.
   --fill is set inline from the script (percentage of the range). */
.budget-slider {
  -webkit-appearance: none;
  appearance: none;
  display: block;
  width: 100%;
  height: 1.5rem; /* comfortable touch target around the 6px track */
  background: transparent;
  cursor: pointer;
  --fill: 50%;
}

/* No outline reset here: the global :focus-visible ring draws around the whole input */

.budget-slider::-webkit-slider-runnable-track {
  height: 6px;
  border-radius: var(--radius-full);
  background: linear-gradient(to right, var(--color-primary) var(--fill), var(--color-border) var(--fill));
}

.budget-slider::-moz-range-track {
  height: 6px;
  border-radius: var(--radius-full);
  background: linear-gradient(to right, var(--color-primary) var(--fill), var(--color-border) var(--fill));
}

/* Both thumbs share the same size (Firefox previously rendered a smaller one) */
.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  box-sizing: border-box;
  width: 1.25rem;
  height: 1.25rem;
  margin-top: -7px; /* centre the 20px thumb on the 6px track: (6 - 20) / 2 */
  border-radius: var(--radius-full);
  background: var(--color-primary);
  border: 2px solid var(--color-surface);
  box-shadow: var(--shadow-md);
}

.budget-slider::-moz-range-thumb {
  box-sizing: border-box;
  width: 1.25rem;
  height: 1.25rem;
  border-radius: var(--radius-full);
  background: var(--color-primary);
  border: 2px solid var(--color-surface);
  box-shadow: var(--shadow-md);
}

.budget-slider:hover::-webkit-slider-thumb {
  background: var(--color-primary-hover);
}

.budget-slider:hover::-moz-range-thumb {
  background: var(--color-primary-hover);
}

.budget-scale {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: var(--space-1) var(--space-4);
  margin-top: var(--space-2);
  color: var(--color-text-muted);
  font-size: .813rem;
}

/* ---- Results ---- */
/* Dim the list while a reload is pending */
.refreshing {
  opacity: 0.6;
  transition: opacity 0.15s;
}

/* Large amounts in the display currency (e.g. yen) must wrap rather than overflow the card */
.stat-value {
  overflow-wrap: anywhere;
}

/* 12 columns: at the 1440px desktop width the card is about 1070px wide, so headers wrap
   and cell padding is tightened to keep Urgency and Trend (the most useful columns)
   visible without scrolling. min-width is the fallback: below it the table scrolls inside
   .table-container instead of squeezing the columns or overflowing the page. */
.restock-table {
  min-width: 60rem;
}

.restock-table th,
.restock-table td {
  padding-left: var(--space-2);
  padding-right: var(--space-2);
}

/* Headers may wrap on two lines (the shared th and .num rules force nowrap otherwise) */
.restock-table th,
.restock-table th.num {
  white-space: normal;
  vertical-align: bottom;
}

/* SKUs such as FLT-405 must not break on the hyphen */
.restock-table td:first-child {
  white-space: nowrap;
}

.restock-table td strong {
  color: var(--color-text);
  font-weight: 600;
}

/* Numeric columns, right-aligned (header and cells) */
.num {
  text-align: right;
  white-space: nowrap;
}

.place-order-btn {
  min-height: 2.5rem;
  padding: var(--space-2) var(--space-5);
  background: var(--color-primary);
  color: #ffffff;
  border: 1px solid var(--color-primary);
  border-radius: var(--radius-md);
  font-size: .875rem;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: background-color .15s ease, border-color .15s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: var(--color-primary-hover);
  border-color: var(--color-primary-hover);
}

/* Focus ring comes from the global :focus-visible rule */

/* Disabled: neutral grey surface, clearly distinct from the blue enabled state */
.place-order-btn:disabled {
  background: var(--color-surface-muted);
  border-color: var(--color-border-strong);
  color: var(--color-text-muted);
  cursor: not-allowed;
}

/* Success banner (the error banner uses the shared .error) */
.confirmation {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-3);
  background: var(--color-success-soft);
  border: 1px solid var(--color-success);
  color: var(--color-success-text);
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-md);
  margin-bottom: var(--space-4);
  font-size: .938rem;
}

.confirmation-details {
  margin-left: var(--space-3);
}

/* Same colour as the banner text: the primary blue has too little contrast on the green background */
.confirmation-link {
  color: inherit;
  font-weight: 600;
  text-decoration: underline;
  white-space: nowrap;
}

.confirmation-link:hover {
  text-decoration: none;
}

.empty-state {
  text-align: center;
  padding: var(--space-6) var(--space-4);
  color: var(--color-text-muted);
  font-size: .938rem;
}

@media (max-width: 767.98px) {
  /* Budget value above the slider, details on their own line */
  .budget-header {
    flex-direction: column;
    align-items: flex-start;
  }

  .place-order-btn {
    width: 100%;
  }

  .confirmation-details {
    display: block;
    margin-left: 0;
  }
}
</style>
