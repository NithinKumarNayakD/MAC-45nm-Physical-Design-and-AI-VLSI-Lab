module h_mult_approx_8bit (
    input  signed [7:0] a,
    input  signed [7:0] b,
    output signed [15:0] product
);

    wire signed [15:0] exact_product;
    reg  signed [15:0] approx_product;

    assign exact_product = a * b;

    always @(*) begin

        approx_product = exact_product;

        // Approximate the lower 4 product bits.
        // Higher bits are kept accurate.
        approx_product[0] = exact_product[0];

        approx_product[1] = exact_product[1];

        approx_product[2] =
            exact_product[2] ^ exact_product[1];

        approx_product[3] =
            exact_product[3] ^
            (exact_product[2] & exact_product[1]);

    end

    assign product = approx_product;

endmodule