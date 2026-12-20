/** Lab | Restrict DynamoDB and outbound payment calls to the checkout role. */
package festiveops.shop;

import java.net.URI;
import java.util.Map;
import software.amazon.awssdk.services.dynamodb.model.AttributeValue;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;

@Configuration
@ConditionalOnProperty(name = "APP_ROLE", havingValue = "checkout")
class CheckoutConfig {
    /** Share one thread-safe SDK client until Spring closes the context. */
    @Bean
    DynamoDbClient orders() {
        return DynamoDbClient.create();
    }

    /** Share a payment connection pool with a positive millisecond connection timeout. */
    @Bean
    HttpClient client(@Value("${PAYMENT_TIMEOUT_MS}") int timeout) {
        return HttpClient.newBuilder().connectTimeout(Duration.ofMillis(timeout)).build();
    }

    /** Send a bodyless POST to the configured service, without following redirects. */
    @Bean
    Checkout.Authorize authorize(HttpClient client, DynamoDbClient db,
            @Value("${PAYMENT_URL}") URI primary, @Value("${STANDBY_URL:}") String standby,
            @Value("${ROUTING_TABLE:}") String table) {
        return () -> {
            URI base = primary;
            if (!table.isBlank()) {
                var row = db.getItem(r -> r.tableName(table).consistentRead(true).key(Map.of(
                    "pk", AttributeValue.fromS("ROUTE#payment"), "sk", AttributeValue.fromS("CURRENT")))).item();
                if (!row.isEmpty()) {
                    base = switch (row.get("upstream").s()) {
                        case "primary" -> primary;
                        case "standby" -> URI.create(standby);
                        default -> throw new IllegalStateException("Invalid upstream");
                    };
                }
            }
            var request = HttpRequest.newBuilder(base.resolve("/pay"))
                .timeout(client.connectTimeout().orElseThrow())
                .POST(HttpRequest.BodyPublishers.noBody()).build();
            return client.send(request, HttpResponse.BodyHandlers.discarding()).statusCode() == 200;
        };
    }
}
