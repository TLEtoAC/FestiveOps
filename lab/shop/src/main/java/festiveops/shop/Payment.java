/** Lab | Simulate latency without storing any payment data or charging a card. */
package festiveops.shop;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@ConditionalOnProperty(name = "APP_ROLE", havingValue = "payment")
class Payment {
    private final int delay;

    Payment(@Value("${PAYMENT_DELAY_MS}") int delay) {
        if (delay < 0) throw new IllegalArgumentException("Negative payment delay");
        this.delay = delay;
    }

    /** Delay this request in milliseconds, returning 503 if interrupted and 200 otherwise. */
    @PostMapping("/pay")
    void pay() {
        try {
            Thread.sleep(delay);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE);
        }
    }
}
