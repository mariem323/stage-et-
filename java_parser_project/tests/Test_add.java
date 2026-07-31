import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertEquals;

public class Test_add {
    @Test
    public void testPositiveValues() {
        Calculator calculator = new Calculator();
        assertEquals(5, calculator.add(2, 3));
    }

    @Test
    public void testNegativeValues() {
        Calculator calculator = new Calculator();
        assertEquals(-5, calculator.add(-2, -3));
    }

    @Test
    public void testZero() {
        Calculator calculator = new Calculator();
        assertEquals(0, calculator.add(0, 0));
    }

    @Test
    public void testBoundaryValues() {
        Calculator calculator = new Calculator();
        assertEquals(Integer.MAX_VALUE, calculator.add(Integer.MAX_VALUE - 1, 1));
        assertEquals(Integer.MIN_VALUE, calculator.add(Integer.MIN_VALUE + 1, -1));
    }
}