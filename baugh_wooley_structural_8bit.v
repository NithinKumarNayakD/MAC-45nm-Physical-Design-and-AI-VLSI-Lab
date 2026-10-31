module baugh_wooley_structural_8bit (
    input  signed [7:0] a,
    input  signed [7:0] b,
    output signed [15:0] product
);

    // =========================================================
    // Baugh-Wooley partial products
    // =========================================================

    integer i;
    integer j;

    reg [15:0] positive_part;
    reg [15:0] negative_a;
    reg [15:0] negative_b;
    reg [15:0] sign_sign;

    always @(*) begin

        positive_part = 16'b0;
        negative_a   = 16'b0;
        negative_b   = 16'b0;
        sign_sign    = 16'b0;

        // -----------------------------------------------------
        // Positive partial products
        // a[6:0] × b[6:0]
        // -----------------------------------------------------

        for (i = 0; i < 7; i = i + 1) begin
            for (j = 0; j < 7; j = j + 1) begin

                if (a[i] & b[j])
                    positive_part = positive_part + (16'b1 << (i+j));

            end
        end

        // -----------------------------------------------------
        // Negative partial products involving a[7]
        // -----------------------------------------------------

        for (j = 0; j < 7; j = j + 1) begin

            if (a[7] & b[j])
                negative_a = negative_a + (16'b1 << (j+7));

        end

        // -----------------------------------------------------
        // Negative partial products involving b[7]
        // -----------------------------------------------------

        for (i = 0; i < 7; i = i + 1) begin

            if (a[i] & b[7])
                negative_b = negative_b + (16'b1 << (i+7));

        end

        // -----------------------------------------------------
        // Sign × sign term
        // -----------------------------------------------------

        if (a[7] & b[7])
            sign_sign = 16'b0100_0000_0000_0000;

    end

    // =========================================================
    // Baugh-Wooley correction
    //
    // -N = (~N) + 1
    //
    // There are two negative partial-product groups,
    // therefore two correction +1 terms.
    // =========================================================

    wire [15:0] corrected_negative_a;
    wire [15:0] corrected_negative_b;

    assign corrected_negative_a =
            (~negative_a) + 16'd1;

    assign corrected_negative_b =
            (~negative_b) + 16'd1;

    // =========================================================
    // Final product
    // =========================================================

    assign product =
            positive_part +
            corrected_negative_a +
            corrected_negative_b +
            sign_sign;

endmodule