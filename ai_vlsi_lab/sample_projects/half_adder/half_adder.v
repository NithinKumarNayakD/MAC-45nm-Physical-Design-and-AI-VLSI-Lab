// Half Adder RTL Module
// Adds two 1-bit inputs (a, b) and produces sum and carry.
module half_adder (
    input  wire a,
    input  wire b,
    output wire sum,
    output wire carry
);
    assign sum   = a ^ b;
    assign carry = a & b;
endmodule
