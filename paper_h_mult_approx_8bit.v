module paper_h_mult_approx_8bit (
    input signed [7:0] a,
    input signed [7:0] b,
    output signed [15:0] product
);

    wire signed [15:0] exact_product;
    reg signed [15:0] approx_product;

    paper_h_mult_8bit exact_mult (
        .a(a),
        .b(b),
        .product(exact_product)
    );

    always @(*) begin

        approx_product = exact_product;

        approx_product[0] = exact_product[0];

        approx_product[1] = exact_product[1];

        approx_product[2] =
            exact_product[2] ^ exact_product[1];

        approx_product[3] =
            exact_product[3] ^
            (exact_product[2] & exact_product[1]);

        approx_product[4] =
            exact_product[4] ^
            (exact_product[3] & exact_product[2]);

        approx_product[15:5] =
            exact_product[15:5];

    end

    assign product = approx_product;

endmodule