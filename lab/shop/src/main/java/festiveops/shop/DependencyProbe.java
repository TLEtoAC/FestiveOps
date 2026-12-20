/** Lab | Check only the two configured synthetic payment services. */
package festiveops.shop;

import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.web.bind.annotation.*;

@RestController
@ConditionalOnProperty(name = "APP_ROLE", havingValue = "checkout")
class DependencyProbe {
    private final HttpClient client;
    private final String primary, standby;

    DependencyProbe(HttpClient client, @Value("${PAYMENT_URL}") String primary,
                    @Value("${STANDBY_URL:}") String standby) {
        this.client = client;
        this.primary = primary;
        this.standby = standby;
    }

    private boolean healthy(String base) throws InterruptedException {
        try {
            var request = HttpRequest.newBuilder(URI.create(base + "/pay")).timeout(Duration.ofMillis(800))
                    .POST(HttpRequest.BodyPublishers.noBody()).build();
            return client.send(request, HttpResponse.BodyHandlers.discarding()).statusCode() == 200;
        } catch (java.io.IOException e) {
            return false;
        }
    }

    /** A failed or slow dependency cannot qualify as a failover destination. */
    @GetMapping("/dependencies")
    Map<String, Boolean> probe() throws InterruptedException {
        return Map.of("Primary", healthy(primary), "Standby", healthy(standby));
    }
}
