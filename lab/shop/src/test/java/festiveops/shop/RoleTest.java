/** Lab | Verify Spring isolates each role without network calls or cloud credentials. */
package festiveops.shop;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

import static org.assertj.core.api.Assertions.assertThat;

class RoleTest {
    private final ApplicationContextRunner context = new ApplicationContextRunner()
            .withUserConfiguration(Shop.class);

    @Test
    void paymentStartsWithoutOrderAccess() {
        context.withPropertyValues("APP_ROLE=payment", "PAYMENT_DELAY_MS=0")
                .run(app -> assertThat(app).hasSingleBean(Payment.class)
                        .doesNotHaveBean(Checkout.class).doesNotHaveBean(CheckoutConfig.class));
    }

    @Test
    void invalidRoleCannotServeHealth() {
        context.withPropertyValues("APP_ROLE=unknown")
                .run(app -> assertThat(app).hasFailed());
    }
}
