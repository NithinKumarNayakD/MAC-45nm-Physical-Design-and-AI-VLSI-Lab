module h_mult_8bit (
    input  signed [7:0] a,
    input  signed [7:0] b,
    output signed [15:0] product
);

    // Exact baseline multiplier.
    // This is our golden reference before approximation.
    assign product = a * b;

endmodule