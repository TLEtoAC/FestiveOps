/** Exercise conditional route changes against two loopback synthetic processors. */
package festiveops.shop;

import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.net.URI;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.Test;
import software.amazon.awssdk.services.dynamodb.DynamoDbClient;
import software.amazon.awssdk.services.dynamodb.model.*;
import static org.junit.jupiter.api.Assertions.*;

class RoutingTest {
    private static HttpServer server(int code) throws Exception {
        var server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/pay", exchange -> {
            exchange.sendResponseHeaders(code, -1);
            exchange.close();
        });
        server.start();
        return server;
    }

    /** Read the route on each checkout and never accept arbitrary destinations. */
    @Test void followsRouteAndRestores() throws Exception {
        var route = new AtomicReference<>("primary");
        var db = new DynamoDbClient() {
            public String serviceName() { return "dynamodb"; }
            public void close() {}
            public GetItemResponse getItem(GetItemRequest req) {
                assertTrue(req.consistentRead());
                assertEquals("ROUTE#payment", req.key().get("pk").s());
                return GetItemResponse.builder().item(Map.of("upstream", AttributeValue.fromS(route.get()))).build();
            }
        };
        var primary = server(503);
        var standby = server(200);
        try {
            var cfg = new CheckoutConfig();
            var auth = cfg.authorize(cfg.client(2000), db,
                    URI.create("http://127.0.0.1:" + primary.getAddress().getPort()),
                    "http://127.0.0.1:" + standby.getAddress().getPort(), "routing");
            assertFalse(auth.approved());
            route.set("standby");
            assertTrue(auth.approved());
            route.set("primary");
            assertFalse(auth.approved());
            route.set("unknown");
            assertThrows(IllegalStateException.class, auth::approved);
        } finally {
            primary.stop(0);
            standby.stop(0);
        }
    }
}
